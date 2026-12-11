# Dashboard BookScope

Dashboard là ứng dụng Streamlit tiếng Việt đọc dữ liệu BookScope đã công bố
trong PostgreSQL. Bốn trang bám theo mục 10 của [đặc tả kỹ thuật](BookScope.pdf).
Luồng tra cứu tên sách hoặc tác giả và biểu đồ theo tháng tham chiếu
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

| Trang | Dữ liệu và thao tác |
| --- | --- |
| Tổng quan | `ALL_ELIGIBLE_AGG`. Chọn khoảng tháng và định dạng. Xem tổng lượt mượn trong kỳ, MoM/YoY của tháng cuối, tỷ trọng hai định dạng, vùng thời gian có sự cố và snapshot nguồn. |
| Sách & Xếp hạng | `SELECTED_DETAIL`. Tìm theo tên sách hoặc tác giả, đổi giữa hạng lượt mượn 3 tháng và hạng tăng trưởng 3 tháng. Mở lịch sử 12, 24 hoặc 36 tháng của bản ghi, xem nhãn trend và truy vết tháng quan sát. |
| Hỗ trợ quyết định | `SELECTED_DETAIL`. Đọc điểm đã công bố theo tháng, định dạng và chế độ `FLAGGED`, `RAW` hoặc `EXCLUDED`. Xem V/G/S, tập so sánh, cửa sổ bằng chứng, lý do, giới hạn và kết quả của ba chế độ. Tra tên sách hoặc tác giả để xem giải thích khi điểm trống. |
| Độ tin cậy dữ liệu | Gate DQ hiện tại, phép kiểm theo kỳ và trường, bản ghi cách ly, timeline sự cố, lịch sử pipeline và bảng snapshot của publication. Có thể chọn DQ dùng để công bố hoặc lần DQ mới nhất khi hai lần khác nhau. |

Sách & Xếp hạng và Hỗ trợ quyết định hiển thị **Bản ghi cohort có quan sát**
và **Độ phủ lượt mượn của cohort** ngay dưới thông tin phạm vi. Hai thẻ đọc
`active_book_records` và `cohort_coverage` từ `gold.monthly_overview`, theo
tháng, định dạng và publication đang phục vụ. Độ phủ là tỷ lệ lượt mượn
detail trên tổng lượt mượn overview cùng tháng/định dạng, hiển thị hai chữ số
thập phân. Số bản ghi có quan sát bao gồm bản ghi có 0 lượt mượn. Tìm kiếm,
Top-K và chế độ sự cố không đổi hai chỉ số này; tập so sánh chấm điểm là chỉ
tiêu riêng. Thiếu chỉ số hiển thị `—`.

Tab Pipeline & lineage cho phép chọn từng lần chạy thực, xem trạng thái,
thời gian bắt đầu/kết thúc theo giờ Việt Nam và thời lượng từng bước. Bước
lỗi có vùng mở rộng để đọc lỗi đã lưu. Sidebar tự thu gọn trên màn hình hẹp.

Font Arial được dùng thống nhất cho tiêu đề, nội dung, bộ lọc, bảng dữ liệu
và biểu đồ để hiển thị tiếng Việt đồng bộ. Cấu hình font Streamlit nằm trong
`.streamlit/config.toml`; CSS và biểu đồ dùng cùng họ font. Không tải font từ
dịch vụ bên ngoài.

CSV mang phiên bản và phạm vi phục vụ việc đối chiếu. Tên sách và tác giả được
tra cứu trong cohort. Khoảng trống trên chuỗi biểu thị tháng thiếu quan sát.
Giá trị 0 xuất hiện khi có đúng 0 lượt mượn được ghi nhận. Khi chọn cả hai định
dạng, MoM/YoY được tính từ tổng theo đúng tháng lịch và cùng phạm vi. Biểu đồ
tỷ trọng luôn dùng cả hai định dạng trong khoảng tháng đã chọn.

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

Kết quả chốt G6, run thực và các checksum CSV được ghi trong
[biên bản nghiệm thu](dashboard_acceptance_2026-12-11.md) và
[bằng chứng JSON](evidence/dashboard_acceptance_2026-12-11.json).

Kiểm thử PostgreSQL cần một bộ publication đầy đủ. Bài kiểm thử chuyển con
trỏ Gold cần thêm một Gold đã công bố để mô phỏng chuyển phiên bản trong giao
dịch rollback. Các kiểm thử Streamlit xác minh cả bốn trang và trạng thái
thiếu dữ liệu đáng tin cậy ở kỳ sự cố.

<details>
<summary>Ảnh đầu trang Tổng quan</summary>

Ảnh minh họa [library-shelves.webp](../src/modules/dashboard/library-shelves.webp)
được tạo bằng công cụ ImageGen tích hợp và tối ưu về WebP.

> Wide 3:2 landscape editorial photograph for the right half of a narrow dashboard hero about library loans. Intimate close-up of vertical rows of real clothbound library books on oak shelving, rich forest green, muted teal, warm cream and amber book spines; soft indirect window light from upper right, natural rich shadow and lightly visible wood grain. Low contrast on the left edge so it can blend into a dark forest-green background via CSS. Refined contemporary library photography, detailed but understated. Frame straight on, slightly oblique shelf perspective. Full bleed. No people, legible lettering, graphics, typography, signage, brands, buttons, or interface.

</details>

# Lộ trình mở rộng dữ liệu SPL từ 04/2005

**Cập nhật 25/12/2026.** Pipeline đã nhận khoảng tháng động và xử lý chi tiết toàn phạm vi. MVP đang phục vụ 01/2023–12/2025. Bước tiếp theo là đo dung lượng thực tế và thời gian chạy trước khi nạp toàn bộ lịch sử.

## 1. Phạm vi đã chốt

| Quyết định | Phạm vi |
| --- | --- |
| Nguồn | Seattle Public Library, dataset Seattle Open Data `tmmm-ytt6` |
| Thời gian | 2005-04 đến tháng hoàn tất mới nhất có trên nguồn |
| Tài liệu | Chỉ `BOOK`, `REGPRINT`, `LARGEPRINT`, `EBOOK`, `Ebook`, `AUDIOBOOK`, `Audiobook`, `COMIC` |
| Chi tiết | Lấy mọi bản ghi nguồn thuộc phạm vi, giữ nguyên dòng nguồn, không lọc theo cohort 1.000 |
| UW | Chưa làm trong lộ trình này |
| Cập nhật | Backfill toàn lịch sử, sau đó chạy hàng tháng |
| Đích | Raw → Bronze → Silver → Data Quality → Gold → publication/dashboard |
| Nghiệm thu | Đủ tháng, đủ dòng trong phạm vi, đối soát được nguồn, chạy lại được và cập nhật định kỳ được |

## 2. Các giai đoạn và tiêu chí nghiệm thu

### Giai đoạn 0 - Khảo sát nguồn và sức chứa

- [x] Đối soát [257 tháng liên tiếp](stage0_source_profile_2026-12-23.md) từ 04/2005 đến 08/2026 với tổng độc lập của SPL.
- [x] Phân loại 75 mã, giữ 8 mã, loại 67 mã và chặn công bố khi xuất hiện mã mới chưa duyệt.
- [ ] Đo dung lượng Raw nén, tăng trưởng Bronze, Silver, Gold, chỉ mục, WAL và schema tạm trên các kỳ đại diện. Dự trù thêm dung lượng sao lưu, snapshot chạy lại và các phiên bản công bố.

### Giai đoạn 1 - Khoảng tháng và phạm vi dữ liệu

- [x] [Runner](pipeline_runner.md) xác định tháng cuối từ SPL một lần cho mỗi run mới. Khi khôi phục theo UUID, runner giữ nguyên khoảng đã chốt.
- [x] Truyền cùng lịch và scope qua ingestion, Bronze, Silver, DQ và Gold. dbt sinh lịch từ hai tháng biên. Mỗi tháng cần hai snapshot, số dòng overview phụ thuộc các định dạng thực sự có mặt.
- [x] Tách `SELECTED_DETAIL` dùng cohort 2023 và `ALL_ELIGIBLE_DETAIL` lấy mọi dòng thuộc tám mã. Cả hai giữ ID và mã gốc cho truy vết.
- [x] Xác minh [MVP đã công bố](mvp_validation.md) và [pipeline mô phỏng 257 tháng](stage1_period_scope.md#kết-quả-kiểm-thử).

### Giai đoạn 2 - Kiểm thử đầu cuối với dữ liệu thật

- [x] Tải đủ chi tiết bốn tháng đại diện. Đối soát 626.578 dòng đến DQ và công bố thử tháng 04/2005 đến Gold.
- [ ] Chạy thử một năm liên tục đến Gold trong database riêng. Đo thời gian phân trang, chạy lại, đối soát, tạo bảng đặc trưng và truy vấn dashboard.
- [ ] Đánh giá [`book_monthly_features`](../dbt_bookscope/models/gold/book_monthly_features.sql). Số dòng tăng theo số khóa sách nhân số tháng, kể cả những tháng thiếu quan sát.
- [ ] Chốt kích thước từng đợt và sức chứa cần thiết trước khi công bố toàn kỳ.

### Giai đoạn 3 - Nạp toàn bộ lịch sử

- [ ] Dùng [lệnh tải Raw](stage1_period_scope.md#tải-lịch-sử-vào-raw) với `--resume`. Nếu chia đợt theo năm, dùng cùng thư mục và kiểm tra checksum, số dòng và lượt của từng tháng.
- [ ] Chốt khoảng cần công bố, kiểm tra đủ cả hai luồng đến tháng nguồn đã chọn, sau đó chạy Bronze, Silver, DQ và Gold trên cùng phạm vi.
- [ ] Xác minh lineage, tính duy nhất của ID, tổng theo tháng và định dạng, trạng thái thiếu quan sát, khả năng replay và khả năng truy xuất lại MVP.
- [ ] Kiểm tra dashboard ở hai đầu lịch và các tháng có `COMIC`. Các module phân tích sau Gold vẫn giới hạn ở cohort.

### Giai đoạn 4 - Cập nhật hằng tháng

- [ ] Chạy lại theo tháng với cùng mốc đầu và `--end latest`. Kiểm tra độ trễ so với tháng đã kết thúc theo giờ Seattle.
- [ ] Xác định số tháng cần rà soát lại khi SPL sửa dữ liệu. Tạo snapshot mới cho tháng cần tải lại vì `--resume` tái sử dụng dữ liệu đã xác minh.
- [ ] Tự động lập lịch và cảnh báo khi nguồn chậm, xuất hiện mã lạ, đối soát sai hoặc công bố thất bại.
- [ ] Nghiệm thu một chu kỳ thực tế, kiểm tra chạy lại không nhân đôi dữ liệu và bản trước vẫn khả dụng khi có lỗi.

Chỉ đánh dấu hoàn tất toàn lịch sử khi đủ mọi tháng đến mốc nguồn của lần chạy, mọi kiểm tra bắt buộc đạt và phiên bản đã công bố có thể xác minh lại.

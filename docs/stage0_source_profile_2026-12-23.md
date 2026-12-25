# Giai đoạn 0 - Khảo sát nguồn SPL

Khảo sát ngày 23/12/2026, cập nhật phân loại và đối soát trực tiếp ngày **25/12/2026**. Nguồn [Checkouts by Title](https://data.seattle.gov/Community-and-Culture/Checkouts-by-Title/tmmm-ytt6) cung cấp thống kê theo tháng. Một dòng có thể ghi nhận nhiều lượt mượn.

## Phạm vi quan sát

SPL có dữ liệu **257 tháng liên tiếp** từ 04/2005 đến 08/2026. Tháng lịch cuối đã kết thúc ở Seattle khi kiểm tra là 11/2026. Truy vấn `--end latest` tìm tháng có dữ liệu trên SPL trong số các tháng đã kết thúc. Các tháng chưa xuất hiện trên nguồn không được gán 0.

| Phạm vi | Số mã | Dòng nguồn | Lượt mượn |
| --- | ---: | ---: | ---: |
| Toàn bộ SPL | 75 | 51.804.190 | 179.616.971 |
| Được giữ | 8 | 40.614.838 | 125.739.604 |
| Đã loại | 67 | 11.189.352 | 53.877.367 |
| Chưa phân loại | 0 | 0 | 0 |

| Định dạng | Dòng nguồn | Lượt mượn |
| --- | ---: | ---: |
| `PRINT_BOOK` | 25.882.479 | 74.687.955 |
| `EBOOK` | 9.890.188 | 30.554.077 |
| `AUDIOBOOK` | 4.820.679 | 20.451.491 |
| `COMIC` | 21.492 | 46.081 |

## Cách đối soát

1. Gom 8.770 nhóm theo tháng, `materialtype` và `usageclass`. So khớp với các thống kê đã lưu và phân phối nguồn trong manifest tổng quan của MVP.
2. Áp dụng [mapping 8 mã](material_type_review.md) cho 1.180 nhóm trong phạm vi. Đối chiếu số dòng và tổng lượt với truy vấn độc lập cho **từng tháng**. Cả 257 tháng đều khớp.
3. Tổng hợp theo định dạng cho 780 cặp tháng × định dạng có dữ liệu. Giữ riêng số dòng vật lý và tổng lượt mượn.

[Danh mục JSON](evidence/stage0_source_inventory_2026-12-23.json) giữ thời điểm khảo sát, phiên bản mapping, phân phối từng mã, mẫu và checksum. Ba mẫu 5.000 dòng vào 04/2005, 01/2023 và 08/2026 chỉ chứa `BOOK` do thứ tự truy vấn. Không dùng các mẫu này để ước lượng dung lượng cho cả bốn định dạng.

## Kết luận

Đã kiểm tra độ phủ lịch, phân loại và tổng nguồn. Các con số lịch sử là kết quả truy vấn tổng hợp. [Kiểm thử chi tiết](stage1_period_scope.md#kết-quả-kiểm-thử) dùng bốn tháng thật và một bộ mô phỏng toàn kỳ. Dự toán dung lượng PostgreSQL, chỉ mục, WAL và bảng tạm khi xây Gold vẫn thuộc [kế hoạch mở rộng](full_history_expansion_plan.md).

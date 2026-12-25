# Phạm vi sách của BookScope

Ngày 25/12/2026, mapping `v2_2026_12_25` giữ **8 mã** và loại **67 mã** trong [75 mã SPL đã quan sát](evidence/stage0_source_inventory_2026-12-23.json). Mỗi dòng trong danh mục có số tháng quan sát, số dòng nguồn, số lượt mượn và quyết định phân loại.

## Tám mã được giữ

Số liệu dưới đây là tổng hợp nguồn SPL từ **04/2005 đến 08/2026**. Cột cuối cho biết số lượt của cùng mã trong [MVP 01/2023–12/2025](mvp_validation.md).

| `MaterialType` gốc | `material_family` | `format_key` | Dòng nguồn lịch sử | Lượt mượn lịch sử | Lượt mượn MVP |
| --- | --- | --- | ---: | ---: | ---: |
| `BOOK` | BOOK | PRINT_BOOK | 25.791.712 | 74.358.276 | 7.923.815 |
| `REGPRINT` | BOOK | PRINT_BOOK | 74.200 | 293.267 | 93.729 |
| `LARGEPRINT` | BOOK | PRINT_BOOK | 16.567 | 36.412 | 20.189 |
| `EBOOK` | BOOK | EBOOK | 9.685.032 | 29.937.728 | 8.388.338 |
| `Ebook` | BOOK | EBOOK | 205.156 | 616.349 | 616.349 |
| `AUDIOBOOK` | AUDIOBOOK | AUDIOBOOK | 4.697.512 | 19.887.468 | 7.350.788 |
| `Audiobook` | AUDIOBOOK | AUDIOBOOK | 123.167 | 564.023 | 564.023 |
| `COMIC` | COMIC | COMIC | 21.492 | 46.081 | 0 |
| **Tổng** | **3 nhóm** | **4 định dạng** | **40.614.838** | **125.739.604** | **24.957.231** |

`COMIC` chỉ xuất hiện trong 19 tháng từ 11/2016 đến 05/2018. MVP có ba định dạng phát sinh dữ liệu và 108 cặp tháng × định dạng. Hệ thống không tạo dòng tổng quan bằng 0 cho cặp không có dữ liệu.

## Quy tắc áp dụng

- So khớp chính xác và phân biệt hoa thường theo [cấu hình phạm vi](../configs/project_foundation.json). `UsageClass`, tiêu đề, chủ đề và ISBN không quyết định việc đưa một dòng vào phạm vi.
- [Danh sách loại trừ](../configs/source_ingestion.json) bao gồm cả mã ghép như `BOOK, ER` và `REGPRINT, SOUNDDISC`. Không tách một phần mã để tính lượt mượn.
- Giữ mã gốc ở Raw, Bronze và Silver. Khi đối chiếu cohort và tạo khóa Gold, áp dụng hai alias `Ebook → EBOOK` và `Audiobook → AUDIOBOOK`. Ba mã sách in vẫn phân biệt trong khóa bản ghi.
- Mã mới ngoài cả hai danh sách được đánh dấu `UNREVIEWED` và chặn công bố cho tới khi rà soát. Phân phối nguồn giữ cả các mã ngoài phạm vi để đối soát.
- `ALL_ELIGIBLE_AGG` và `ALL_ELIGIBLE_DETAIL` dùng cùng danh sách được duyệt. `SELECTED_DETAIL` giới hạn thêm theo nhóm khóa đã chọn năm 2023.

Xem [kết quả khảo sát nguồn](stage0_source_profile_2026-12-23.md) và [cách chọn phạm vi khi chạy](stage1_period_scope.md).

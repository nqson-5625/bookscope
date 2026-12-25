# BookScope MVP - Kiểm tra dữ liệu sau khi áp dụng 8 mã MaterialType

Ngày 25/12/2026 (giờ Việt Nam) - SPL - 01/2023–12/2025 - PostgreSQL cục bộ

**Đã công bố MVP.** Không phát hiện dòng nạp trùng theo ID nguồn, khóa của các bảng hoặc nội dung chi tiết khi bỏ ID. Tổng lượt mượn khớp ở tất cả các bước đối soát. Có 19 nhóm ISBN và định dạng liên quan đến nhiều khóa sách ở các tháng khác nhau.

[Quy tắc phân loại](material_type_review.md) - [Đối soát lịch sử SPL](stage0_source_profile_2026-12-23.md) - [Lệnh xác minh](../README.md#xác-nhận-bản-công-bố)

## 1. Phạm vi và kết quả

| Thuộc tính | Giá trị |
| --- | --- |
| Pipeline | `4cc222e9-c172-4258-8040-0b4ececbbb29` - `PUBLISHED` - 7/7 bước thành công |
| Mapping và định danh | `v2_2026_12_25` - `cohort_tuple_v2` |
| Phiên bản hiện hành | `32074cb95e7beea9b3cfed43e45b577bcdd7d40f500a7c092a93d6f492607468` |
| SHA-256 đầu ra Gold | `36055b8dbb9ec1c89cd2b1e761d3b02cde406e2dc6237ceb091de927e5a73e71` |
| Lần kiểm tra chất lượng | `19ac7803-ab53-4141-ae53-b724d4b64071` - `PASS` |
| Dữ liệu đầu vào | 36 snapshot tổng hợp và 36 snapshot chi tiết, kiểm tra Raw đạt, không có lỗi |
| Phân tích | Trend Analytics, Incident Awareness, Decision Support và Analytics Evaluation đều chạy và xác thực thành công |
| Dashboard | Truy vấn của ứng dụng trả đúng phiên bản đã công bố, 36 tháng tổng quan, 25 tháng đánh giá, 108 dòng tổng quan |

| MaterialType gốc | Định dạng | Dòng nguồn theo SPL | Lượt mượn tổng quan | Dòng chi tiết | Lượt mượn chi tiết |
| --- | --- | ---: | ---: | ---: | ---: |
| `BOOK` | `PRINT_BOOK` | 3.000.634 | 7.923.815 | 8.337 | 348.433 |
| `REGPRINT` | `PRINT_BOOK` | 29.516 | 93.729 | 0 | 0 |
| `LARGEPRINT` | `PRINT_BOOK` | 9.479 | 20.189 | 0 | 0 |
| `EBOOK` | `EBOOK` | 2.500.656 | 8.388.338 | 10.687 | 711.035 |
| `Ebook` | `EBOOK` | 205.156 | 616.349 | 930 | 40.266 |
| `AUDIOBOOK` | `AUDIOBOOK` | 1.429.273 | 7.350.788 | 12.120 | 949.597 |
| `Audiobook` | `AUDIOBOOK` | 123.167 | 564.023 | 580 | 31.404 |
| `COMIC` | `COMIC` | 0 | 0 | 0 | 0 |
| **Tổng** |  | 7.297.881 | 24.957.231 | 32.654 | 2.080.735 |

**Tổng quan** dùng `ALL_ELIGIBLE_AGG`. SPL trả 180 nhóm theo tháng, mã tài liệu và lớp sử dụng, đại diện cho 7.297.881 dòng nguồn. Có 7 mã phát sinh dữ liệu. `COMIC` nằm trong mapping và không có lượt mượn trong kỳ. Hai cặp mã `EBOOK`/`Ebook` và `AUDIOBOOK`/`Audiobook` đều xuất hiện trong các tháng riêng biệt.

**Chi tiết** dùng `SELECTED_DETAIL`, gồm 1.000 khóa chọn theo lượt mượn năm 2023, trong đó có 421 sách nói, 361 sách điện tử và 218 sách in. Có 2.080.735 lượt trong phạm vi này. Các lượt đó đã nằm trong tổng quan. Chỉ kiểm tra được từng ID nguồn ở phạm vi chi tiết. Đối với tổng quan, phép kiểm tra dựa trên khóa và tổng của các nhóm SPL trả về.

| Năm | Dòng nguồn theo SPL | Lượt mượn tổng quan | Lượt mượn chi tiết |
| --- | --- | --- | --- |
| 2023 | 2.405.255 | 8.432.417 | 1.059.374 |
| 2024 | 2.330.120 | 7.709.429 | 626.631 |
| 2025 | 2.562.506 | 8.815.385 | 394.730 |

Xem kết quả [Trend](trend_analytics.md), [Incident](incident_awareness.md), [Decision](decision_support.md) và [đánh giá hồi cứu](analytics_evaluation.md) trên cùng phiên bản Gold. Các truy vấn tổng hợp cần lọc theo `data_version` hoặc dùng view `gold.current_*`.

## 2. Kiểm tra nạp trùng và đối chiếu dữ liệu

Các truy vấn chỉ dùng snapshot thuộc phiên bản đã công bố trong `ops.publication_snapshots` và lọc `data_version` tại Gold và các bảng phân tích. Cột **Dòng dư** là tổng số dòng vượt quá một dòng cho từng khóa trong phạm vi này.

| Bảng hoặc tập dữ liệu | Khóa kiểm tra | Dòng | Dòng dư |
| --- | --- | --- | --- |
| Raw chi tiết | `:id` trên cả 36 tháng | 32.654 | 0 |
| Raw chi tiết | Toàn bộ nội dung sau khi bỏ `:id` | 32.654 | 0 |
| Raw tổng hợp | Tháng, MaterialType, UsageClass | 180 | 0 |
| `bronze.checkout_records` | `snapshot_id, source_row_number` | 32.834 | 0 |
| `silver.detail_records` | `snapshot_id, source_row_number` | 32.654 | 0 |
| `silver.detail_records` | `source_id` | 32.654 | 0 |
| `silver.detail_records` | `month_start, source_id` | 32.654 | 0 |
| `silver.overview_groups` | `snapshot_id, source_row_number` | 180 | 0 |
| `silver.overview_groups` | `month_start, materialtype_raw, usageclass_raw` | 180 | 0 |
| `gold.overview_source_lineage` | `snapshot_id, source_row_number` | 180 | 0 |
| `gold.book_source_lineage` | `snapshot_id, source_row_number` | 32.654 | 0 |
| `gold.monthly_overview` | `month_start, format_key` | 108 | 0 |
| `gold.book_monthly_stats` | `book_record_key, month_start` | 29.692 | 0 |
| `gold.book_monthly_features` | `book_record_key, month_start` | 36.000 | 0 |
| `ds.overview_trends` | `month_start, format_key` | 108 | 0 |
| `ds.incident_overview` | `month_start, format_key` | 108 | 0 |
| `ds.incident_comparisons` | `month_start, format_key` | 108 | 0 |
| `ds.book_trends` | `book_record_key, month_start` | 36.000 | 0 |
| `ds.incident_books` | `book_record_key, month_start` | 36.000 | 0 |
| `ds.decision_scores` | `book_record_key, evaluation_month, incident_mode` | 75.000 | 0 |
| `ds.evaluation_reports` | `trend_rules_version, incident_policy_version, score_version, evaluation_version` | 1 | 0 |

- Cả 32.834 dòng Raw đều khớp với Bronze theo snapshot, số thứ tự dòng và nội dung. Có 32.654 ID chi tiết khác nhau và không thiếu ID. Bronze và Silver khớp về ID, tháng, mã tài liệu và số lượt.
- Mỗi dòng Silver có đúng một dòng truy vết ở Gold. Có 2.308 nhóm sách theo tháng nhận từ 2 đến 8 dòng nguồn khác ID. Tất cả 29.692 nhóm đều khớp tổng lượt và số ID nguồn sau khi cộng. Bảng đặc trưng có đủ 1.000 khóa × 36 tháng.
- Cả 108 nhóm tổng quan theo tháng và định dạng đều khớp số dòng nguồn và lượt mượn. Phần chi tiết trên từng nhóm khớp với tổng lấy từ `gold.book_monthly_stats`.
- Trong 1.772 kết quả kiểm tra chất lượng có 0 lỗi chặn, 180 cảnh báo theo tháng về thiếu metadata và 0 dòng bị cách ly. Mỗi tháng có 5 loại cảnh báo. Silver ghi nhận 284 dòng thiếu ISBN và 110 dòng thiếu ở mỗi trường tác giả, năm xuất bản, nhà xuất bản và chủ đề. Một dòng có thể thiếu nhiều trường.

## 3. Các trường hợp cần phân biệt

**Cùng thông tin mô tả, khác lượt mượn.** Khi bỏ cả `:id` và `checkouts`, có hai cặp dòng trùng các trường còn lại. Cả hai thuộc `Uncataloged Folder or Bag--DWN`, được SPL gắn mã `BOOK`. Chưa có căn cứ loại bỏ các dòng này.

| Tháng | ID nguồn thứ nhất | Lượt | ID nguồn thứ hai | Lượt |
| --- | --- | --- | --- | --- |
| 2024-05 | `row-mhgg_j9rj-tjve` | 28 | `row-xbk9_6suk.7xad` | 2 |
| 2024-06 | `row-8tjw_whty~9pu4` | 16 | `row-98m8_nwgu~kntb` | 4 |

**Biến thể thông tin sách.** 1.000 bộ khóa tiêu đề, tác giả, mã tài liệu của nhóm và kiểu mượn đều khác nhau. Có 999 tiêu đề nguyên gốc, còn 993 khi loại khoảng trắng hai đầu và bỏ phân biệt hoa thường. Với *Braiding Sweetgrass*, ISBN `9781571318718`, hai tên tác giả xuất hiện lần lượt trong 01–06/2023 (535 lượt) và 07/2023–12/2025 (2.987 lượt). Việc giữ khóa nguồn có thể chia lịch sử một ấn bản thành nhiều chuỗi khi xếp hạng.

## 4. Đối chiếu ISBN

Đã tách danh sách ISBN, bỏ khoảng trắng và dấu gạch nối, xác minh chữ số kiểm tra và quy đổi ISBN-10 hợp lệ sang ISBN-13. 284 dòng thiếu ISBN và 7 dòng ghi `NA` không tham gia so khớp ISBN. Có 11 nhóm sách điện tử và 8 nhóm sách nói, liên quan đến 37 khóa khác nhau. Một khóa có thể có nhiều ISBN. Không có hai dòng cùng ISBN hợp lệ, định dạng và tháng. Các khoảng dưới đây chỉ thể hiện tháng thực sự có dữ liệu trong nhóm chi tiết.

<details>
<summary>Xem các khóa sách thuộc 19 nhóm ISBN</summary>

| ISBN-13 | Định dạng | Tiêu đề và tác giả theo SPL | Tháng ghi nhận |
| --- | --- | --- | --- |
| `9780063251991` | `EBOOK` | Demon Copperhead: A Novel — Barbara Kingsolver | 2023-01 đến 2023-02 |
| `9780063251991` | `EBOOK` | Demon Copperhead: An Oprah's Book Club Pick — Barbara Kingsolver | 2023-03 đến 2023-04 |
| `9780063251991` | `EBOOK` | Demon Copperhead: A Pulitzer Prize Winner — Barbara Kingsolver | 2023-05 đến 2023-11 |
| `9780593158692` | `EBOOK` | Carrie Soto Is Back: A Novel — Taylor Jenkins Reid | 2023-01 đến 2023-05 |
| `9780593158692` | `EBOOK` | Carrie Soto Is Back — Taylor Jenkins Reid | 2023-06 đến 2025-12 |
| `9780593243749` | `EBOOK` | Hello Beautiful (Oprah's Book Club): A Novel — Ann Napolitano | 2023-03 đến 2023-05 |
| `9780593243749` | `EBOOK` | Hello Beautiful: Oprah's Book Club — Ann Napolitano | 2023-06 đến 2024-01 |
| `9780593420331` | `EBOOK` | Trust — Hernan Diaz | 2023-01 đến 2023-04, 2024-02 đến 2025-12 |
| `9780593420331` | `EBOOK` | Trust (Pulitzer Prize Winner) — Hernan Diaz | 2023-05 đến 2024-01 |
| `9780735211308` | `EBOOK` | Atomic Habits: Tiny Changes, Remarkable Results: An Easy & Proven Way to Build Good Habits & Break Bad Ones — James Clear | 2023-01 đến 2023-05 |
| `9780735211308` | `EBOOK` | Atomic Habits — James Clear | 2023-06 đến 2024-01 |
| `9781250145314` | `EBOOK` | A World of Curiosities: Chief Inspector Gamache Novel Series, Book 18 — Louise Penny | 2023-01 đến 2023-02, 2023-04 đến 2023-09 |
| `9781250145314` | `EBOOK` | A World of Curiosities — Louise Penny | 2023-03, 2023-10 đến 2025-12 |
| `9781427201447` | `AUDIOBOOK` | Dune: Dune Series, Book 1 (unabridged) — Frank Herbert | 2023-01 đến 2023-02 |
| `9781427201447` | `AUDIOBOOK` | Dune: Book One in the Dune Chronicles (unabridged) — Frank Herbert | 2023-04 đến 2023-12 |
| `9781442369375` | `AUDIOBOOK` | All the Light We Cannot See: A Novel (unabridged) — Anthony Doerr | 2023-01 đến 2023-03, 2023-09 đến 2025-12 |
| `9781442369375` | `AUDIOBOOK` | All the Light We Cannot See: a Novel (unabridged) — Anthony Doerr | 2023-04 đến 2023-08 |
| `9781461836148` | `AUDIOBOOK` | The Fellowship of the Ring (unabridged) — J.R.R. Tolkien | 2023-03, 2023-08 đến 2024-04, 2024-07 đến 2025-05 |
| `9781461836148` | `AUDIOBOOK` | The Fellowship of the Ring: Lord of the Rings Series, Book 1 (unabridged) — J.R.R. Tolkien | 2023-04 đến 2023-07 |
| `9781490640723` | `AUDIOBOOK` | A Court of Mist and Fury: A Court of Thorns and Roses Series, Book 2 (unabridged) — Sarah J. Maas | 2023-01 đến 2023-02 |
| `9781490640723` | `AUDIOBOOK` | A Court of Mist and Fury (unabridged) — Sarah J. Maas | 2023-03 đến 2024-04, 2024-07 đến 2025-05 |
| `9781490640747` | `AUDIOBOOK` | A Court of Thorns and Roses: A Court of Thorns and Roses Series, Book 1 (unabridged) — Sarah J. Maas | 2023-01 đến 2023-02 |
| `9781490640747` | `AUDIOBOOK` | A Court of Thorns and Roses (unabridged) — Sarah J. Maas | 2023-03 đến 2024-04, 2024-07 đến 2025-05 |
| `9781501139246` | `EBOOK` | The Seven Husbands of Evelyn Hugo: A Novel — Taylor Jenkins Reid | 2023-01 đến 2023-02, 2023-10 đến 2025-12 |
| `9781501139246` | `EBOOK` | The Seven Husbands of Evelyn Hugo: a Novel — Taylor Jenkins Reid | 2023-03 đến 2023-09 |
| `9781508236610` | `AUDIOBOOK` | The Seven Husbands of Evelyn Hugo: A Novel (unabridged) — Taylor Jenkins Reid | 2023-01 đến 2023-02, 2023-09 đến 2025-12 |
| `9781508236610` | `AUDIOBOOK` | The Seven Husbands of Evelyn Hugo: a Novel (unabridged) — Taylor Jenkins Reid | 2023-03 đến 2023-08 |
| `9781571318718` | `EBOOK` | Braiding Sweetgrass: Indigenous Wisdom, Scientific Knowledge and the Teachings of Plants — Robin Kimmerer | 2023-01 đến 2023-06 |
| `9781571318718` | `EBOOK` | Braiding Sweetgrass: Indigenous Wisdom, Scientific Knowledge and the Teachings of Plants — Robin Wall Kimmerer | 2023-07 đến 2025-12 |
| `9781668001233` | `EBOOK` | It Starts with Us: A Novel — Colleen Hoover | 2023-01 đến 2023-10 |
| `9781668001233` | `EBOOK` | It Starts with Us — Colleen Hoover | 2023-11 đến 2024-04 |
| `9781705047538` | `AUDIOBOOK` | The Fellowship of the Ring (unabridged) — J.R.R. Tolkien | 2023-03, 2023-08 đến 2024-04, 2024-07 đến 2025-05 |
| `9781705047538` | `AUDIOBOOK` | The Fellowship of the Ring: Lord of the Rings Series, Book 1 (unabridged) — J.R.R. Tolkien | 2023-04 đến 2023-07 |
| `9781797136134` | `AUDIOBOOK` | One Italian Summer: A Novel (unabridged) — Rebecca Serle | 2023-01 đến 2023-02, 2023-09 đến 2025-12 |
| `9781797136134` | `AUDIOBOOK` | One Italian Summer: a Novel (unabridged) — Rebecca Serle | 2023-03 đến 2023-08 |
| `9781982166816` | `EBOOK` | One Italian Summer: a Novel — Rebecca Serle | 2023-01 đến 2023-07 |
| `9781982166816` | `EBOOK` | One Italian Summer: A Novel — Rebecca Serle | 2023-08 đến 2025-12 |
| `9781982168452` | `EBOOK` | Cloud Cuckoo Land: A Novel — Anthony Doerr | 2023-01 đến 2023-02, 2023-08 đến 2025-12 |
| `9781982168452` | `EBOOK` | Cloud Cuckoo Land: a Novel — Anthony Doerr | 2023-03 đến 2023-07 |

</details>

Các nhóm trên là ứng viên để đối chiếu ấn bản khi cần phân tích lịch sử theo sách. Kiểm tra này giữ nguyên cách nhận diện theo bản ghi nguồn của MVP.

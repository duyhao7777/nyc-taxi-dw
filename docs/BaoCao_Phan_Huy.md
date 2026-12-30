# PHẦN BÁO CÁO GIAI ĐOẠN 2 – KIẾN TRÚC, MAPPING, TỰ ĐỘNG HÓA VÀ KIỂM THỬ

## 1. Kiến trúc và phạm vi triển khai

Nhóm triển khai kho dữ liệu NYC Yellow Taxi theo kiến trúc Source → Staging → DDS trên SQL Server, database `NYCTaxi_DW`. Mage AI điều phối các tác vụ ETL; schema `meta` quản lý nhật ký và trạng thái nạp. Source gồm Parquet theo tháng, CSV Taxi Zones và Shapefile phục vụ bản đồ giai đoạn sau. Phạm vi ưu tiên là dữ liệu có mã PU/DO LocationID từ khoảng năm 2015, sau khi xác minh schema từng file; không khẳng định toàn bộ 2015–2026 đã được hỗ trợ hoặc nạp.

```mermaid
flowchart TD
 A[Taxi Zones CSV] --> B[stg.taxi_zone]
 C[Yellow Trip Parquet] --> D[Chuẩn hóa + TC27/TC28 theo chunk]
 D --> E[stg.yellow_trip]
 D --> F[stg.yellow_trip_reject]
 B --> G[dds.dim_location]
 H[DDS Static SQL] --> I[7 Dimension tĩnh: dim_date, dim_time, dim_vendor, dim_payment_type, dim_rate_code, dim_passenger_group, dim_distance_band]
 E --> J[dds.fact_trip]
 G --> J
 I --> J
 J --> K[Kiểm thử đối soát SQL 08 / 05 / 06 / 07]
 M[meta.etl_batch / etl_load_control / etl_error_log] --- D
 M --- J
```

## 2. Data Mapping

Tài liệu `docs/mapping.xlsx` trong repo mô tả nguồn → Staging → DDS, quy tắc Reject và các pipeline. Các cột nguồn `VendorID`, `RatecodeID`, `PULocationID`, `DOLocationID` được chuẩn hóa thành `vendor_id`, `rate_code_id`, `pu_location_id`, `do_location_id`; `Airport_fee/airport_fee` được chuẩn hóa `airport_fee`. Ba trường phụ phí mới thiếu hoặc NULL được điền 0 theo code hiện tại. `stg_trip_id` là khóa BIGINT IDENTITY; `batch_id` INT, `source_file`, `source_row_number` truy vết ETL. Bảng reject lưu dữ liệu chuẩn hóa và `reject_reason` (nhiều mã cách nhau bằng dấu chấm phẩy), `rejected_at`. Theo cập nhật `TC27`/`TC28` (commit `a779329`), Staging khử dòng nghiệp vụ trùng hoàn toàn xuyên chunk trên 20 cột (`DUPLICATE_ROW`) và **không còn reject** vì riêng `trip_distance <= 0` hoặc `NULL`.

Tại DDS hiện hành (`sql/03_dds/03_dds_tables.sql`), mô hình sao đã triển khai đầy đủ **8 bảng chiều vật lý** đúng thiết kế GĐ1: `dds.dim_date` (4.383 ngày, 2015–2026), `dds.dim_time` (1.440 phút/ngày, 4 khung giờ), `dds.dim_location` (265 zone + 1 dòng Unknown `location_id=-1`), `dds.dim_vendor` (5 dòng), `dds.dim_payment_type` (8 dòng), `dds.dim_rate_code` (8 dòng), `dds.dim_passenger_group` (4 nhóm) và `dds.dim_distance_band` (6 nhóm, trong đó `Invalid` nhận toàn bộ `trip_distance IS NULL / <= 0 / > 100`). Bảng sự kiện `dds.fact_trip` giữ grain 1 dòng = 1 chuyến hợp lệ từ Staging, mang đầy đủ **11 khóa ngoại chiều** (gồm role-playing Pickup/Dropoff cho Date, Time, Location và 5 chiều còn lại) cùng hai độ đo vật lý `trip_count` (`= 1`) và `trip_duration` (`DATEDIFF(MINUTE, pickup_datetime, dropoff_datetime)`). Giá trị tiền và cự ly dùng `DECIMAL(10,2)`, `passenger_count` dùng `TINYINT` theo DDL thực tế (lưu ý `DECIMAL(10,2)` có cùng nhóm kích thước 9 bytes với `DECIMAL(18,2)` trong SQL Server).

## 3. Điều phối tự động hóa ETL

Pipeline `master_etl` nhận `period_key` dạng YYYY-MM, hoặc `auto`. Hàm `run_master` kiểm tra file đầu vào, calendar và khóa ứng dụng SQL Server; gọi các block thành phần theo thứ tự: đọc/làm sạch/nạp Taxi Zones → nạp Trip Staging và Reject → đồng bộ Dim Location → nạp Fact → đối soát. Dim Date được sinh bằng DDL như điều kiện trước khi chạy; bản chỉnh sửa mở lịch 2015–2026. Mỗi bước dùng lại hàm metadata của nhóm. Nếu lỗi thì dừng, không chạy bước tiếp theo. Các lần chạy master được tuần tự hóa bởi application lock; không chạy pipeline thành phần độc lập đồng thời.

Đối với dữ liệu lịch sử, file thiếu cột bắt buộc báo lỗi schema thay vì âm thầm bỏ qua. Chế độ `auto` tìm file Parquet cục bộ theo tên chuẩn, xử lý lần lượt những tháng chưa có cả hai trạng thái Success. Không tự tải file từ TLC; công tác đưa file nguồn đúng và đầy đủ vào thư mục là điều kiện vận hành. Chế độ tháng cụ thể vẫn đối soát khi cả hai tầng đã Success.

Tính idempotent: Staging kiểm tra `meta.etl_load_control` theo dataset + period_key, nếu chưa Success thì dọn phần nạp dở theo source_file; Fact kiểm tra control và thay thế theo kỳ trong một transaction. Dim Location đồng bộ cập nhật/insert, không DELETE các khóa đang được Fact tham chiếu. Zones xóa và nạp lại trong cùng transaction. Nếu bước nạp Staging lỗi, dữ liệu đã commit theo chunk có thể còn lại đến khi retry; không mô tả là rollback toàn bộ tháng. Không tự động sửa dữ liệu đã Success bị sai; cần điều tra và quy trình reload được nhóm duyệt.

Lịch chính thức đã cấu hình trên Mage v0.9.80: trigger `master_etl_daily`, tần suất Cron `0 19 * * *` theo UTC (02:00 ngày hôm sau giờ Việt Nam), runtime variable period_key=`auto`. Trigger đã từng active và được tạm tắt để nạp hai kỳ mở rộng; cần bật lại, `skip if running=true`; cần giữ Mage và SQL Server hoạt động, máy không ngủ. Cấu hình cuối cần được lưu lại bằng Update trigger in code trước khi commit. Hướng dẫn vận hành chung được tích hợp trong `README.md` (mục Master ETL).

## 4. Kiểm thử và đối soát

Test Plan `docs/Test_Plan_Huy.md` gồm 29 test case (`TC01–TC29`): kiểm tra số dòng, tổng tiền, FK, NULL, grain, log, reject, mô hình 8 chiều, `TC27` (khử trùng nghiệp vụ), `TC28` (giữ `distance <= 0 / NULL` vào `Invalid`), schema evolution, retry, idempotency và lịch chạy. Script `08_master_period_checks.sql` xuất bảng 18 điều kiện PASS/FAIL theo từng kỳ. Hàm `reconcile` của master kiểm tra số dòng, tổng tiền, số tiền không NULL, lineage, đủ 11 khóa chiều, độ đo `trip_count`/`trip_duration` và metadata trước khi trả thành công.

**Phạm vi: 6 kỳ (2024-01, 2024-05, 2024-06, 2025-01, 2025-05, 2025-06) — commit `a779329` (nghiệm thu ngày 30/12/2026 trên SQL Server 2022 Developer Edition 64-bit trong Docker, ODBC Driver 17, Python `.venv`):**
- Python Unit Test (`tests/test_master_etl.py`): **3/3 PASS** (`test_months`, `test_quality`, `test_dedup_within_and_across_chunks`, `0,068s`).
- SQL theo kỳ (`sql/05_tests/08_master_period_checks.sql`): **18/18 PASS mỗi kỳ × 6 kỳ = 108/108 PASS** (đã gồm `TC13–TC16` mô hình 8 chiều và `TC27–TC28`).
- SQL toàn hệ thống (`sql/05_tests/05_reconcile_checks.sql`): **8/8 PASS**.
- Tổng cộng **119/119 lượt kiểm thử** trong ba bộ chính thức đều PASS. Kiểm thử thiếu file (`TC20`) và chuẩn hóa CBD fee (`TC23`) đạt PASS; các test `TC21`, `TC22`, `TC26` giữ nguyên trạng thái `NOT RUN`. *(Ghi chú: kỳ `2024-02` chỉ thuộc đợt kiểm thử GĐ2 trước đây và đã được lưu trữ riêng sang `data/archive_gd2/`.)*

## 5. Kết quả thực nghiệm bản tích hợp

### 5.1. Số liệu nạp và đối soát (`Phạm vi: 6 kỳ (2024-01, 2024-05, 2024-06, 2025-01, 2025-05, 2025-06) — commit a779329`)

| Kỳ | Source read | Staging hợp lệ | Reject | Trùng (`TC27`) | `Invalid` distance (`TC28`) | Fact | Doanh thu Staging = Fact (USD) | SQL 08 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 2024-01 | 2.964.624 | 2.926.157 | 38.467 | 0 | 56.245 | 2.926.157 | 80.297.643,19 | 18/18 PASS |
| 2024-05 | 3.723.833 | 3.662.499 | 61.334 | 0 | 44.383 | 3.662.499 | 106.569.640,54 | 18/18 PASS |
| 2024-06 | 3.539.193 | 3.476.070 | 63.123 | 0 | 47.495 | 3.476.070 | 100.117.093,73 | 18/18 PASS |
| 2025-01 | 3.475.226 | 3.328.705 | 146.521 | 0 | 75.772 | 3.328.705 | 89.420.985,46 | 18/18 PASS |
| 2025-05 | 4.591.845 | 4.201.731 | 390.114 | 0 | 108.564 | 4.201.731 | 123.311.950,17 | 18/18 PASS |
| 2025-06 | 4.322.960 | 3.978.291 | 344.669 | 0 | 108.053 | 3.978.291 | 117.563.335,72 | 18/18 PASS |
| **Tổng** | **22.617.681** | **21.573.453** | **1.044.228** | **0** | **440.512** | **21.573.453** | **617.280.648,81** | **108/108 PASS** |

Tỷ lệ hợp lệ **95,38%**, tỷ lệ reject **4,62%** (theo thống kê SQL 06). Số dòng đọc bằng tổng hợp lệ và reject ở cả 6 kỳ; số dòng Staging hợp lệ bằng Fact và tổng tiền khớp tuyệt đối đến cent (`617.280.648,81 USD`). Toàn bộ `440.512` chuyến có `trip_distance <= 0 / NULL / > 100` đều được giữ ở Staging và ánh xạ chính xác vào nhóm `Invalid` của `dds.dim_distance_band` (`0` reject `DISTANCE_LE_ZERO`). Thời gian nạp tuần tự 6 kỳ đạt `2.202,3 giây` (`247,7s` – `487,0s`/kỳ).

### 5.2. Kiểm thử chạy lại và Mage

- **Kiểm chứng P15 idempotency (`30/12/2026`, `Phạm vi: 6 kỳ — commit a779329`):** Chạy `python scripts/run_master_etl.py --auto` trên thư mục đã nạp đủ 6 kỳ trả về `rc=0`, `"mode": "auto"`, `"all_pending_completed": true`, `"results": []`, `"skipped": 6` (không nạp trùng kỳ nào). Cấu hình trigger trong repo `mage_etl/pipelines/master_etl/triggers.yaml` xác nhận `master_etl_daily` đang `status: active`, `schedule_interval: 0 19 * * *` (UTC = 02:00 VN), `skip_if_previous_running: true`, `variables.period_key: auto`.
- Các lượt kiểm thử Mage GĐ2 (lưu giữ làm minh chứng hồi quy Scheduler): Run ID 1 (`master_etl_manual`, `2025-01`) Done; Run ID 2 (`master_etl_daily`, `auto`) Done; thử nghiệm cron `*/2 * * * *` phát hiện và khắc phục lỗi mất biến `period_key` (Run ID 3–4 Failed → Run ID 5 Done), sau đó khôi phục lịch `0 19 * * *` active.

### 5.3. Kiểm thử bổ sung và đối soát toàn kho

**Kiểm thử thiếu file nguồn (TC20).** Chọn kỳ `2025-12` chưa có file trong thư mục nguồn: `Test-Path` trả về `False`, `run_master` phát sinh `FileNotFoundError`, `meta.etl_load_control` không ghi nhận kỳ này và Staging có 0 dòng. Kết quả PASS.

**Kiểm thử thay đổi schema (TC23 — phạm vi 6 kỳ, `commit a779329`):** Kiểm tra cột `cbd_congestion_fee` trong `stg.yellow_trip` theo năm:

| Năm | Số chuyến hợp lệ | Tổng CBD fee (USD) | Số NULL |
|---|---:|---:|---:|
| 2024 (01, 05, 06) | 10.064.726 | 0,00 | 0 |
| 2025 (01, 05, 06) | 11.508.727 | 6.131.566,75 | 0 |

Kết quả phù hợp quy tắc điền `0` cho các kỳ năm 2024 chưa có cột `cbd_congestion_fee` và giữ nguyên giá trị thực năm 2025 (`0` NULL).

**Đối soát toàn hệ thống (`sql/05_tests/05_reconcile_checks.sql` — 8/8 PASS):**

| Nội dung kiểm tra | Kết quả thực tế | Đánh giá |
|---|---|---|
| 8 bảng chiều DDS đủ dữ liệu | 8 / 8 | PASS |
| Số dòng Fact bằng Staging | 21.573.453 = 21.573.453 | PASS |
| Dòng Fact thiếu khóa chiều hoặc sai độ đo | 0 | PASS |
| Số ETL batch Failed | 0 | PASS |
| Batch Staging sai cân bằng read = loaded + rejected | 0 | PASS |
| Danh mục Taxi Zones | 265 | PASS |
| Số dòng Staging bằng tổng `rows_loaded` trong log | 21.573.453 = 21.573.453 | PASS |
| `SUM(total_amount)` Staging bằng Fact | 617.280.648,81 = 617.280.648,81 | PASS |

| Bảng | Số dòng cuối cùng | Bảng | Số dòng cuối cùng |
|---|---:|---|---:|
| `stg.taxi_zone` | 265 | `dds.dim_location` | 266 |
| `stg.yellow_trip` | 21.573.453 | `dds.dim_vendor` | 5 |
| `stg.yellow_trip_reject` | 1.044.228 | `dds.dim_payment_type` | 8 |
| `dds.dim_date` | 4.383 | `dds.dim_rate_code` | 8 |
| `dds.dim_time` | 1.440 | `dds.dim_passenger_group` | 4 |
| `dds.fact_trip` | 21.573.453 | `dds.dim_distance_band` | 6 |

### 5.4. Thống kê dữ liệu bị loại (`sql/05_tests/06_reject_statistics.sql`, 6 kỳ — `commit a779329`)

| Kỳ | Tỷ lệ Reject (%) |
|---|---:|
| 2024-01 | 1,30 |
| 2024-05 | 1,65 |
| 2024-06 | 1,78 |
| 2025-01 | 4,22 |
| 2025-05 | 8,50 |
| 2025-06 | 7,97 |
| **Toàn kho (6 kỳ)** | **4,62** |

| Nhóm lý do Reject phổ biến | Số bản ghi | Tỷ lệ trong Reject (%) |
|---|---:|---:|
| `NEGATIVE_FARE` | 522.756 | 50,06 |
| `NEGATIVE_FARE;INVALID_TOTAL_AMOUNT` | 381.198 | 36,51 |
| `DROPOFF_LE_PICKUP` | 138.003 | 13,22 |
| `INVALID_TOTAL_AMOUNT` | 1.926 | 0,18 |
| `OUT_OF_PERIOD` | 165 | 0,02 |
| `DURATION_EXCEEDS_24H` | 111 | 0,01 |

Sau khi áp dụng `TC28` (không reject riêng `trip_distance <= 0`), tỷ lệ loại toàn kho giảm từ 7,48% (đợt 5 kỳ GĐ2) xuống còn **4,62%**; không ghi nhận bản ghi trùng hoàn toàn (`DUPLICATE_ROW = 0`) trên 6 tệp nguồn. Các nhóm lý do là giá trị nguyên vẹn của `reject_reason`, không phải tần suất độc lập từng mã lỗi.

### 5.5. Tổng hợp trạng thái Test Plan (`Phạm vi: 6 kỳ — commit a779329`, 30/12/2026)

| Trạng thái | Số test case | Mã |
|---|---:|---|
| PASS – đạt trong phạm vi đã kiểm thử | 24 | TC01–TC17, TC19, TC20, TC23, TC25, TC27, TC28, TC29 |
| PARTIAL – kiểm chứng một phần | 2 | TC18, TC24 |
| NOT RUN – chưa thực hiện | 3 | TC21, TC22, TC26 |
| **Tổng** | **29** | TC01–TC29 |

Python Unit Test đạt **3/3**, SQL 08 đạt **108/108** (18 điều kiện × 6 kỳ), SQL 05 đạt **8/8**; tổng **119/119 lượt PASS** chỉ tính ba bộ kiểm thử chính thức này (không đồng nghĩa 29/29 test case đã PASS). `TC27` và `TC28` đã chuyển từ `GAP` sang **`PASS`** sau khi merge commit `a779329` và reload thật 6 kỳ; `TC18` chưa so sánh riêng `location_key` trước/sau; `TC24` đã có log CLI `--auto` xác nhận `skipped: 6` trên thư mục đã nạp hết nhưng vẫn cần thêm log CLI riêng lúc phát hiện kỳ mới; `TC21`, `TC22`, `TC26` giữ nguyên `NOT RUN`.

### 5.6. Minh chứng cần đính kèm khi ghép báo cáo PDF

| Mã | Ảnh minh chứng đã có / cần bổ sung |
|---|---|
| H01 | Số dòng trước ETL và sau lần nạp 2025-01 |
| H02–H04 | SQL 08 đạt 12/12 PASS cho 2025-01, 2024-01, 2024-02 |
| H05 | Terminal chạy lại 2025-01: skip và 7/7 checks True |
| H06 | Giao diện pipeline master_etl và Run ID 1 Done |
| H07 | Logs Run ID 1, tổng tiền và 7/7 checks True |
| H08 | Run ID 2 Done, 1/1 block test PASS |
| H09 | Scheduler Run ID 3–4 Failed và Run ID 5 Done sau sửa; cron chính thức, period_key=auto |
| H10 | Unit test lần cuối: Ran 2 tests in 0.037s, OK |
| H11 | Đã có: truy vấn số dòng toàn kho sau khi nạp năm kỳ; Git diff xác nhận lịch cuối đã lưu vào code vẫn cần kiểm tra |
| H12–H13 | SQL 08 đạt 12/12 PASS cho 2025-05 và 2025-06 |
| H14 | Cần bổ sung nếu còn lưu: log CLI auto phát hiện kỳ mới và bỏ qua kỳ cũ |
| H15 | Terminal kiểm thử thiếu file 2025-12 và kết quả truy vấn control rỗng, Staging 0 dòng |
| H16 | Truy vấn CBD fee theo năm và số NULL |
| H17 | SQL 05: 6/6 PASS và đối soát doanh thu toàn kho |
| H18 | SQL 06: thống kê Reject theo kỳ và lý do |
| H19 | Dung lượng data file và transaction log sau năm kỳ |

Bảng trên là danh mục minh chứng từ ảnh và log thực nghiệm đã cung cấp hoặc cần bổ sung, để nhóm chèn khi ghép báo cáo PDF; ảnh chưa được nhúng vào Markdown. Các kiểm thử chưa có minh chứng ghi PARTIAL hoặc NOT RUN, không đánh dấu 25/25 PASS.

## 6. Hạn chế và hướng hoàn thiện

Các khác biệt thiết kế GĐ1 trước đây (đủ 8 bảng chiều + độ đo vật lý `trip_count`/`trip_duration`, khử trùng nghiệp vụ `TC27` và giữ `trip_distance <= 0 / NULL` vào nhóm `Invalid` `TC28`) đã được khắc phục và kiểm chứng trên phạm vi chính thức **6 kỳ (`2024-01`, `2024-05`, `2024-06`, `2025-01`, `2025-05`, `2025-06`) — commit `a779329`** *(kỳ `2024-02` chỉ thuộc đợt kiểm thử GĐ2 trước đây)*. Sau khi reload đủ 6 kỳ trên **SQL Server 2022 Developer Edition** (Docker), file dữ liệu `NYCTaxi_DW.mdf` đạt **11.272,00 MB** (sử dụng 11.239,69 MB) và `NYCTaxi_DW_log.ldf` đạt **5.064,00 MB** (sử dụng 2.878,46 MB) — vượt giới hạn 10.240 MB của SQL Server Express nên cần sử dụng Developer Edition cho môi trường học tập/kiểm thử. Các hạng mục còn mở: `TC21`, `TC22`, `TC26` vẫn đang `NOT RUN`; `TC18` và `TC24` cần bổ sung minh chứng chi tiết hơn nếu mở rộng phạm vi; các trường tiền NULL hoặc ngoại lai ngoài bộ quy tắc G9 cần tiếp tục theo dõi khi mở rộng sang nhiều kỳ hơn.

## 7. Kết luận

Phần kiến trúc, Data Mapping, điều phối Master ETL và kiểm thử đã hoàn thiện theo đúng mô hình sao **8 Dimension + 1 Fact** cùng chính sách làm sạch **TC27/TC28** và nghiệm thu thành công trên phạm vi **6 kỳ (`2024-01`, `2024-05`, `2024-06`, `2025-01`, `2025-05`, `2025-06`) — commit `a779329`** với **119/119 lượt PASS** (`108/108` SQL 08, `8/8` SQL 05, `3/3` Python unit test) và đối soát tuyệt đối (`21.573.453` chuyến hợp lệ, `617.280.648,81 USD`). Cơ chế tự động `run_master_etl.py --auto` đã xác nhận idempotency (`skipped: 6`) và cấu hình lịch `master_etl_daily` (`0 19 * * *` UTC, `period_key=auto`, `skip_if_previous_running=true`) đã được lưu trong code. Kết quả đủ cơ sở bàn giao sang giai đoạn OLAP/BI; các kiểm thử âm nâng cao (`TC21`, `TC22`, `TC26`) vẫn được ghi nhận minh bạch ở trạng thái `NOT RUN`.

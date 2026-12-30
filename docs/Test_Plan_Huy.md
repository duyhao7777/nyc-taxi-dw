# TEST PLAN – NYC Yellow Taxi DW (Cập nhật nghiệm thu 6 kỳ — TC27/TC28)

> **Phạm vi: 6 kỳ (2024-01, 2024-05, 2024-06, 2025-01, 2025-05, 2025-06) — commit `a779329`**
> **Ngày chạy nghiệm thu:** 30/12/2026 | **Môi trường:** SQL Server 2022 Developer Edition (64-bit, 16.0.4325.4) trong Docker (`tcp:127.0.0.1,1434`), ODBC Driver 17, Python `.venv`, Mage trigger `master_etl_daily` (`0 19 * * *` UTC). *(Kỳ `2024-02` chỉ thuộc đợt kiểm thử GĐ2 trước đây và đã chuyển sang `data/archive_gd2/`.)*

## A. Phạm vi và nguyên tắc kiểm thử

Đối tượng kiểm thử là mô hình DDS hoàn chỉnh theo GĐ1 & quyết định GĐ3 (`TC27`, `TC28`): tám bảng chiều (`dim_date`, `dim_time`, `dim_location`, `dim_vendor`, `dim_payment_type`, `dim_rate_code`, `dim_passenger_group`, `dim_distance_band`) và bảng sự kiện `fact_trip` với 11 khóa chiều cùng hai độ đo `trip_count`, `trip_duration`.

Ba bộ kiểm thử chính thức được dùng để đối soát:

| Bộ | File | Nội dung | Số kiểm tra |
|---|---|---|---:|
| Theo từng kỳ | `sql/05_tests/08_master_period_checks.sql` | Đối soát số dòng, tổng tiền, grain, khóa ngoại, lineage, metadata, lịch, tám chiều, toàn vẹn khóa chiều, độ đo, `TC27` (khử trùng 20 cột) và `TC28` (`Invalid` distance) | 18 / kỳ × 6 = 108 |
| Toàn hệ thống | `sql/05_tests/05_reconcile_checks.sql` | Đối soát số dòng và tổng tiền toàn kho, trạng thái batch, danh mục zone, tám chiều, khóa chiều | 8 |
| Hồi quy mã | `tests/test_master_etl.py` | Quy tắc chuyển đổi, TC28, mã lỗi kép và TC27 khử trùng trong/xuyên chunk | 3 test method |

Mã điều kiện kiểm thử gồm **TC01–TC16** (tích hợp SQL), **TC17–TC26, TC29** (chức năng, hồi quy, mô hình) và **TC27–TC28** (bổ sung cả trong SQL 08 lẫn unit test theo quyết định GĐ3).

Quy ước: **PASS** = có minh chứng chạy thật đạt; **PARTIAL** = đã kiểm tra một phần kỳ vọng; **NOT RUN** = chưa thực hiện.

## B. Kiểm tra SQL theo từng kỳ (SQL 08 — 108/108 PASS)

Kết quả thực nghiệm ngày **30/12/2026** (`Phạm vi: 6 kỳ (2024-01, 2024-05, 2024-06, 2025-01, 2025-05, 2025-06) — commit a779329`): **cả 18 điều kiện đều PASS ở cả 6 kỳ (108/108 lượt)**.

| ID | Nội dung | Kết quả mong đợi | 2024-01 | 2024-05 | 2024-06 | 2025-01 | 2025-05 | 2025-06 |
|---|---|---|:---:|:---:|:---:|:---:|:---:|:---:|
| TC01 | Danh mục zone | 265 mã, 1–265 | PASS | PASS | PASS | PASS | PASS | PASS |
| TC02 | Source → Staging | log đọc = hợp lệ + loại; khớp bảng | PASS | PASS | PASS | PASS | PASS | PASS |
| TC03 | Staging → bảng sự kiện | số dòng bằng nhau | PASS | PASS | PASS | PASS | PASS | PASS |
| TC04 | Tổng doanh thu | `SUM(total_amount)` khớp đến cent | PASS | PASS | PASS | PASS | PASS | PASS |
| TC05 | Grain bảng sự kiện | Không trùng `stg_trip_id` trong kỳ | PASS | PASS | PASS | PASS | PASS | PASS |
| TC06 | Khóa ngoại và lineage | Không orphan date/location/stg | PASS | PASS | PASS | PASS | PASS | PASS |
| TC07 | Chuyến hợp lệ (G9 + TC28) | 0 dòng vi phạm quy tắc loại | PASS | PASS | PASS | PASS | PASS | PASS |
| TC08 | Lý do loại | Không rỗng | PASS | PASS | PASS | PASS | PASS | PASS |
| TC09 | Metadata | 2 control Success tham chiếu batch Success | PASS | PASS | PASS | PASS | PASS | PASS |
| TC10 | Truy vết nguồn | `source_row_number` không trùng/NULL | PASS | PASS | PASS | PASS | PASS | PASS |
| TC11 | Tổng tiền NULL | 0 dòng | PASS | PASS | PASS | PASS | PASS | PASS |
| TC12 | Lịch | Đủ ngày trong tháng | PASS | PASS | PASS | PASS | PASS | PASS |
| TC13 | Mô hình tám chiều | Đủ 8 bảng chiều theo ngưỡng GĐ1 | PASS | PASS | PASS | PASS | PASS | PASS |
| TC14 | Toàn vẹn khóa chiều | 0 dòng thiếu 11 FK hoặc sai độ đo | PASS | PASS | PASS | PASS | PASS | PASS |
| TC15 | Độ đo của bảng sự kiện | `trip_count = 1`, `trip_duration` khớp | PASS | PASS | PASS | PASS | PASS | PASS |
| TC16 | Doanh thu đi qua chiều | Tổng doanh thu join qua chiều khớp tổng | PASS | PASS | PASS | PASS | PASS | PASS |
| TC27 | Khử dòng nghiệp vụ trùng | 0 nhóm trùng trên 20 cột trong Staging | PASS | PASS | PASS | PASS | PASS | PASS |
| TC28 | Chính sách cự ly (`Invalid`) | `distance <=0/NULL/>100` khớp DDS `Invalid`, 0 reject `DISTANCE_LE_ZERO` | PASS | PASS | PASS | PASS | PASS | PASS |

## C. Kiểm tra toàn hệ thống (SQL 05 — 8/8 PASS)

| Kiểm tra | Mong đợi | Thực tế | Kết quả |
|---|---|---|:---:|
| Tám bảng chiều đủ dữ liệu | 8 | 8 | PASS |
| Dòng sự kiện thiếu khóa chiều hoặc sai độ đo | 0 | 0 | PASS |
| Số dòng bảng sự kiện = số dòng Staging | 21.573.453 | 21.573.453 | PASS |
| Tổng `total_amount` Staging = bảng sự kiện | 617.280.648,81 | 617.280.648,81 | PASS |
| Số dòng Staging = tổng `rows_loaded` trong log | 21.573.453 | 21.573.453 | PASS |
| Danh mục zone | 265 | 265 | PASS |
| Staging: đọc = nạp + loại | 0 batch sai | 0 batch sai | PASS |
| Không có batch ETL Failed | 0 | 0 | PASS |

| Bảng | Số dòng | Bảng | Số dòng |
|---|---:|---|---:|
| `stg.taxi_zone` | 265 | `dds.dim_location` | 266 |
| `stg.yellow_trip` | 21.573.453 | `dds.dim_vendor` | 5 |
| `stg.yellow_trip_reject` | 1.044.228 | `dds.dim_payment_type` | 8 |
| `dds.dim_date` | 4.383 | `dds.dim_rate_code` | 8 |
| `dds.dim_time` | 1.440 | `dds.dim_passenger_group` | 4 |
| `dds.fact_trip` | 21.573.453 | `dds.dim_distance_band` | 6 |

## D. Test chức năng và hồi quy

| ID | Thao tác / input | Kỳ vọng | Trạng thái |
|---|---|---|---|
| TC17 | `python -m unittest discover -s tests -v` | 3 test method (`test_months`, `test_quality`, `test_dedup_within_and_across_chunks`) | **PASS** – 3/3 OK trong `0,068s` (30/12/2026) |
| TC18 | Chạy master cho một kỳ hai lần | Kỳ thứ hai bỏ qua, số dòng và tổng tiền không đổi | **PARTIAL** – đã kiểm chứng skip kỳ đã nạp qua `meta.etl_load_control` và `--auto` (`skipped: 6`); chưa lưu bảng so sánh riêng `location_key` trước/sau |
| TC19 | Nạp kỳ mới sau các kỳ cũ | Kỳ mới được nạp, kỳ cũ giữ nguyên | **PASS** – nạp tuần tự 6 kỳ (`2024-01` → `2025-06`), mỗi kỳ 18/18 PASS và tổng toàn kho khớp 100% |
| TC20 | Tháng không có file (`2025-12`) | Dừng trước khi nạp, báo `FileNotFoundError`; không tạo control hay dữ liệu Staging | **PASS** – đã xác minh từ phiên GĐ2 (`Test-Path=False`, 0 dòng control, 0 dòng Staging) |
| TC21 | Ngắt nạp Staging trên DB thử nghiệm, retry cùng file | Failed/Running cũ được ghi nhận; xóa phần dở theo `source_file`, nạp mới; đối soát PASS | **NOT RUN** |
| TC22 | Giả lập lỗi Fact trên DB thử nghiệm | Fact transaction rollback; Staging giữ nguyên; retry Fact | **NOT RUN** |
| TC23 | Tháng 2024 không có `cbd_congestion_fee` | Điền 0; nạp đúng schema | **PASS** – 2024 (3 kỳ): 10.064.726 chuyến, CBD fee `0,00 USD`, 0 NULL; 2025 (3 kỳ): 11.508.727 chuyến, CBD fee `6.131.566,75 USD`, 0 NULL |
| TC24 | `period_key=auto` với thư mục đã nạp hết, sau đó thử thêm tháng mới | Không nạp lại kỳ hoàn tất; chỉ xử lý kỳ mới | **PARTIAL** – `python scripts/run_master_etl.py --auto` ngày 30/12/2026 trả về `rc=0`, `skipped: 6`, `results: []`; cần lưu thêm log CLI riêng trường hợp thêm 1 tệp mới chưa nạp |
| TC25 | Cấu hình & kích hoạt lịch Mage `master_etl_daily` | Trigger `0 19 * * *` UTC, `period_key=auto`, `skip_if_previous_running=true` | **PASS** – cấu hình trong `mage_etl/pipelines/master_etl/triggers.yaml` khớp chuẩn (`status: active`) và đã có minh chứng chạy đúng lịch từ phiên GĐ2 |
| TC26 | Tệp lịch sử thiếu `LocationID` | Báo schema không hỗ trợ; không đánh dấu Success | **NOT RUN** |
| TC27 | Khử dòng nghiệp vụ trùng hoàn toàn (20 cột, xuyên chunk) | Giữ dòng đầu, đẩy dòng trùng vào Reject (`DUPLICATE_ROW`), 0 nhóm trùng ở Staging | **PASS** – Unit test `test_dedup_within_and_across_chunks` PASS; SQL 08 `TC27` PASS 6/6 kỳ (`0` trùng); SQL 07 D3 `0` nhóm trùng |
| TC28 | Giữ `trip_distance <= 0 / NULL` ở Staging và ánh xạ `Invalid` ở DDS | Không reject `DISTANCE_LE_ZERO`; số dòng `distance <=0/NULL/>100` ở Staging khớp nhóm `Invalid` ở DDS | **PASS** – Unit test `test_quality` PASS; SQL 08 `TC28` PASS 6/6 kỳ (`440.512 = 440.512`, `0` reject `DISTANCE_LE_ZERO`) |
| TC29 | Mô hình tám chiều | Đủ 8 bảng chiều, 11 khóa chiều, `trip_count`, `trip_duration` | **PASS** – `TC13–TC16` PASS trên cả 6 kỳ và SQL 05 đạt 8/8 PASS |

## E. Kết quả chính thức đợt reload 6 kỳ (`30/12/2026` — commit `a779329`)

| Kỳ | Source read | Valid / Fact | Reject | Trùng (`TC27`) | `Invalid` (`TC28`) | SUM Staging = Fact (USD) | Thời gian nạp | SQL 08 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 2024-01 | 2.964.624 | 2.926.157 | 38.467 | 0 | 56.245 | 80.297.643,19 | 247,7s | 18/18 PASS |
| 2024-05 | 3.723.833 | 3.662.499 | 61.334 | 0 | 44.383 | 106.569.640,54 | 355,9s | 18/18 PASS |
| 2024-06 | 3.539.193 | 3.476.070 | 63.123 | 0 | 47.495 | 100.117.093,73 | 335,7s | 18/18 PASS |
| 2025-01 | 3.475.226 | 3.328.705 | 146.521 | 0 | 75.772 | 89.420.985,46 | 319,0s | 18/18 PASS |
| 2025-05 | 4.591.845 | 4.201.731 | 390.114 | 0 | 108.564 | 123.311.950,17 | 456,8s | 18/18 PASS |
| 2025-06 | 4.322.960 | 3.978.291 | 344.669 | 0 | 108.053 | 117.563.335,72 | 487,0s | 18/18 PASS |
| **Tổng** | **22.617.681** | **21.573.453** | **1.044.228** | **0** | **440.512** | **617.280.648,81** | **2.202,3s** | **108/108 PASS** |

### E.1. Thống kê dung lượng sau reload 6 kỳ
- `NYCTaxi_DW.mdf` (ROWS): **11.272,00 MB** (sử dụng 11.239,69 MB) — vượt giới hạn 10.240 MB của SQL Server Express, vận hành ổn định trên SQL Server 2022 Developer Edition.
- `NYCTaxi_DW_log.ldf` (LOG): **5.064,00 MB** (sử dụng 2.878,46 MB).
- `sp_spaceused`: `16.336,00 MB`; ổ đĩa trống: `C:` **27,10 GiB**, `E:` **53,37 GiB**.

### E.2. Thống kê dữ liệu bị loại ở Staging (`06_reject_statistics.sql`)
Tỷ lệ loại theo kỳ: `2024-01`: 1,30%; `2024-05`: 1,65%; `2024-06`: 1,78%; `2025-01`: 4,22%; `2025-05`: 8,50%; `2025-06`: 7,97%; toàn kho: **4,62%**.

| Nhóm lý do (`reject_reason`) | Số dòng | Tỷ lệ trong tổng reject |
|---|---:|---:|
| `NEGATIVE_FARE` | 522.756 | 50,06% |
| `NEGATIVE_FARE;INVALID_TOTAL_AMOUNT` | 381.198 | 36,51% |
| `DROPOFF_LE_PICKUP` | 138.003 | 13,22% |
| `INVALID_TOTAL_AMOUNT` | 1.926 | 0,18% |
| `OUT_OF_PERIOD` | 165 | 0,02% |
| `DURATION_EXCEEDS_24H` | 111 | 0,01% |
| Các tổ hợp kép còn lại | 79 | < 0,01% |

Đếm theo từng quy tắc đơn (không cộng dồn): `NEGATIVE_FARE` 904.009, `INVALID_TOTAL_AMOUNT` 383.158, `DROPOFF_LE_PICKUP` 138.063, `OUT_OF_PERIOD` 168, `DURATION_EXCEEDS_24H` 117, `DUPLICATE_ROW` 0.

## F. Tổng kết

| Trạng thái | Số test case | ID |
|---|---:|---|
| PASS | 24 | TC01–TC17, TC19, TC20, TC23, TC25, TC27, TC28, TC29 |
| PARTIAL | 2 | TC18, TC24 |
| NOT RUN | 3 | TC21, TC22, TC26 |
| **Tổng** | **29** | TC01–TC29 |

- Tổng cộng **119/119 lượt kiểm thử** trong ba bộ chính thức đều **PASS** (`108/108` SQL 08 + `8/8` SQL 05 + `3/3` Python unit test).
- Hai mục `GAP` trước đây (`TC27`, `TC28`) đã được xử lý và kiểm chứng **PASS** trên toàn bộ 6 kỳ.
- Ba mục kiểm thử âm nâng cao (`TC21`, `TC22`, `TC26`) chưa chạy trên DB thử nghiệm riêng nên giữ nguyên **`NOT RUN`**.

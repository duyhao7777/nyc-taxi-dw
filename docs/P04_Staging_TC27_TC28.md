# TÀI LIỆU BÀN GIAO TASK P04 – CẬP NHẬT STAGING THEO TC27 & TC28

* **Hạng mục:** `P04` – Sửa ETL theo quyết định GĐ1 (`TC27`, `TC28`)
* **Người chủ trì:** Nguyễn Phú Hiệu | **Phối hợp:** Huy (kiểm thử), Cường (xác minh nhóm `Invalid` ở DDS)
* **Ngày cập nhật:** 29/12/2026 | **Hạn:** 31/12/2026
* **Phạm vi dữ liệu (đã thống nhất lại):** **6 kỳ** – `2024-01`, `2024-05`, `2024-06`, `2025-01`, `2025-05`, `2025-06` (**22.617.681** dòng nguồn)
* **Trạng thái:** Đã hoàn tất sửa code, cập nhật unit test (`3/3 PASS`), cập nhật SQL test/thống kê và dry-run Python trên cả 6 tệp Parquet thật. **Chờ reload trên SQL Server và lưu log SQL 08/05/06 để chốt PASS toàn diện.**

---

## 1. Mục tiêu và quyết định nghiệp vụ áp dụng

| Mã | Chính sách trước đây | Chính sách mới đã chốt (GĐ3 / GĐ1) | Cách xử lý trong ETL |
|---|---|---|---|
| **TC27** | Chưa khử trùng bản ghi nghiệp vụ hoàn toàn (chỉ skip nạp lặp theo tháng) | **Khử dòng trùng hoàn toàn** theo GĐ1/G9 | So khớp đủ **20 cột nghiệp vụ** (`BUSINESS_COLS`, loại trừ metadata) **trên toàn bộ tệp tháng** (kể cả trùng xuyên ranh giới chunk 100.000 dòng). Giữ bản ghi đầu tiên; đẩy bản ghi trùng vào `stg.yellow_trip_reject` với mã `DUPLICATE_ROW`. |
| **TC28** | Reject các dòng `trip_distance <= 0` hoặc `NULL` ở Staging (`DISTANCE_LE_ZERO`) | **Giữ lại** trong Staging và ánh xạ vào nhóm **`Invalid`** ở DDS, không reject vì riêng khoảng cách | Bỏ quy tắc `DISTANCE_LE_ZERO` khỏi `process_chunk()`. Chỉ reject nếu vi phạm quy tắc G9 khác hoặc `DUPLICATE_ROW`. Phía DDS (`export_fact_trip.py`) đã có sẵn ánh xạ `NULL / <= 0 / > 100 → 'Invalid'`. |

> **Lưu ý về cân bằng đối soát:** Việc đẩy dòng trùng (`TC27`) vào `stg.yellow_trip_reject` giúp bảo toàn nguyên tắc `rows_read = rows_loaded + rows_rejected` và giữ nguyên tính đúng đắn của `TC02`, `TC10`, `05_reconcile_checks.sql` và `reconcile()` trong `master_etl.py`. Nếu một dòng trùng đồng thời vi phạm quy tắc G9 khác, các mã lỗi được nối bằng dấu `;` (ví dụ: `NEGATIVE_FARE;DUPLICATE_ROW`).

---

## 2. Danh sách tệp đã chỉnh sửa

| Tệp | Nội dung thay đổi |
|---|---|
| `mage_etl/data_loaders/load_yellow_trip_to_staging.py` | Bỏ rule `DISTANCE_LE_ZERO`; thêm `BUSINESS_COLS` (20 cột), hàm `_find_duplicates()` (khóa băm 128-bit từ 2 hàm `pd.util.hash_pandas_object` 64-bit độc lập, chuẩn hóa `-0.0 → 0.0` và làm tròn 2 chữ số thập phân); thêm tham số tùy chọn `seen_hashes=None` cho `process_chunk()` để khử trùng toàn file; ghi `TC27 dedup=<n>` vào `meta.etl_batch.message`. |
| `mage_blocks/load_yellow_trip/load_yellow_trip_to_staging.py` | Đồng bộ bản sao trùng khớp byte với `mage_etl/` (SHA256: `19F6416897EB0E2456ED43C069826A8E0CCC89C130E456DB5D29701AF9A62CEA`). |
| `tests/test_master_etl.py` | Cập nhật `test_quality` cho TC28 (`trip_distance = 0 / -0.5 / None / 101` vào `valid`; dòng 102 chỉ còn `NEGATIVE_FARE`). Thêm `test_dedup_within_and_across_chunks` kiểm tra trùng trong chunk, xuyên chunk, khác `batch_id`/`source_row_number`, `-0.0` vs `0.0`, và trùng dòng lỗi. |
| `sql/05_tests/08_master_period_checks.sql` | Cập nhật `TC07` (bỏ điều kiện `trip_distance <= 0 / NULL`). Bổ sung `TC27` (`0` dòng trùng hoàn toàn trong `stg.yellow_trip`) và `TC28` (số dòng `distance <= 0 / NULL / > 100` ở Staging khớp số dòng nhóm `Invalid` ở DDS, và `0` reject `DISTANCE_LE_ZERO`). |
| `sql/05_tests/07_review_staging_yellow_trip.sql` | Cập nhật bảng `exp` cho đủ 6 kỳ; bỏ `distance_bad` khỏi nhóm bắt buộc `= 0`, bổ sung mục `D2` (thống kê `distance` giữ lại) và `D3` (kiểm tra `0` nhóm trùng). |
| `sql/05_tests/06_reject_statistics.sql` | Thay `DISTANCE_LE_ZERO` bằng `DUPLICATE_ROW`; bổ sung mục `4b` (thống kê nhóm `Invalid` TC28) và `4c` (tỷ lệ reject theo `payment_type`). |
| `docs/BaoCao_Phan_Hieu.md` | Cập nhật theo phạm vi 6 kỳ, chính sách TC27/TC28, sửa nhận định về `DECIMAL(10,2)` và tỷ lệ reject `Flex Fare`. |
| `README.md` | Cập nhật mục 10.2 theo quy tắc mới (TC27/TC28). |

---

## 3. Chi tiết kỹ thuật khử trùng toàn file (`TC27`)

* **Tập cột so sánh (`BUSINESS_COLS`, 20 cột):** `vendor_id`, `pickup_datetime`, `dropoff_datetime`, `passenger_count`, `trip_distance`, `rate_code_id`, `store_and_fwd_flag`, `pu_location_id`, `do_location_id`, `payment_type`, `fare_amount`, `extra`, `mta_tax`, `tip_amount`, `tolls_amount`, `improvement_surcharge`, `total_amount`, `congestion_surcharge`, `airport_fee`, `cbd_congestion_fee`.
* **Chuẩn hóa trước khi băm:**
  * Các phụ phí thiếu ở năm cũ (`congestion_surcharge`, `airport_fee`, `cbd_congestion_fee`) điền `0.0`.
  * Toàn bộ cột số thực ép `float64`, làm tròn 2 chữ số, chuyển `-0.0` → `0.0` để tránh khác biệt bit pattern.
  * Cột số nguyên ép nullable `Int16`/`Int32`; `store_and_fwd_flag` cắt khoảng trắng, viết hoa, lấy 1 ký tự (`None` nếu rỗng).
* **Thuật toán:** Mỗi chunk 100.000 dòng băm bằng 2 `hash_key` 64-bit độc lập ghép thành số nguyên 128-bit (`(h1 << 64) | h2`) và đối chiếu với cùng một `seen_hashes = set()` khởi tạo theo từng tệp tháng, sau đó giải phóng bộ nhớ khi sang tệp tiếp theo.
* **Tương thích ngược:** Tham số `seen_hashes=None` là tùy chọn nên các lời gọi cũ 5 tham số vẫn chạy bình thường.

---

## 4. Kết quả kiểm chứng đã thực hiện (29/12/2026)

### 4.1. Unit test Python
* Lệnh: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`
* Kết quả: **PASS – `Ran 3 tests in 0.153s — OK`** (`test_months`, `test_quality`, `test_dedup_within_and_across_chunks`).
* Kiểm tra cú pháp: `py_compile` thành công trên `load_yellow_trip_to_staging.py` (cả `mage_etl/` và `mage_blocks/`) và `scripts/load_yellow_trip.py`.

### 4.2. Dry-run `process_chunk()` trên cả 6 tệp Parquet thật (22.617.681 dòng)
* Thời gian thực thi: `92,7 giây`, exit code `0`. *(Lưu ý: đây là số liệu dry-run bằng Python trước khi nạp SQL Server; sau khi reload thật cần đối chiếu lại `SUM(total_amount)` và count bằng `08_master_period_checks.sql`.)*

| Kỳ | Đọc nguồn | Hợp lệ | Bị loại | Tỷ lệ loại | Trùng (`DUPLICATE_ROW`) | Giữ lại → `Invalid` | `SUM(total_amount)` (USD) |
|:---:|---:|---:|---:|---:|---:|---:|---:|
| **2024-01** | 2.964.624 | 2.926.157 | 38.467 | 1,30% | 0 | 56.245 | 80.297.643,19 |
| **2024-05** | 3.723.833 | 3.662.499 | 61.334 | 1,65% | 0 | 44.383 | 106.569.640,54 |
| **2024-06** | 3.539.193 | 3.476.070 | 63.123 | 1,78% | 0 | 47.495 | 100.117.093,73 |
| **2025-01** | 3.475.226 | 3.328.705 | 146.521 | 4,22% | 0 | 75.772 | 89.420.985,46 |
| **2025-05** | 4.591.845 | 4.201.731 | 390.114 | 8,50% | 0 | 108.564 | 123.311.950,17 |
| **2025-06** | 4.322.960 | 3.978.291 | 344.669 | 7,97% | 0 | 108.053 | 117.563.335,72 |
| **TỔNG** | **22.617.681** | **21.573.453** | **1.044.228** | **4,62%** | **0** | **440.512** | **617.280.648,81** |

### 4.3. Phân rã lý do reject và tác động theo `payment_type`
* **Tổ hợp lý do reject chính (1.044.228 dòng):**
  * `NEGATIVE_FARE`: 522.756 (50,06%)
  * `NEGATIVE_FARE;INVALID_TOTAL_AMOUNT`: 381.198 (36,51%)
  * `DROPOFF_LE_PICKUP`: 138.003 (13,22%)
  * `INVALID_TOTAL_AMOUNT`: 1.926 (0,18%)
  * `OUT_OF_PERIOD`: 165 (0,02%) | `DURATION_EXCEEDS_24H`: 111 (0,01%)
  * `DUPLICATE_ROW`: 0 | `DISTANCE_LE_ZERO`: 0 (đã bỏ quy tắc)
* **So sánh tác động TC28 trên 2 tháng đối chiếu (`2024-01`, `2025-01`):**
  * `2024-01`: hợp lệ tăng **+56.190** dòng (2.869.967 → 2.926.157); tỷ lệ loại giảm 3,19% → **1,30%**.
  * `2025-01`: hợp lệ tăng **+75.636** dòng (3.253.069 → 3.328.705); tỷ lệ loại giảm 6,39% → **4,22%**.
* **Tỷ lệ reject theo `payment_type` (6 kỳ):**

| `payment_type` | Hợp lệ | Bị loại | Tổng | Tỷ lệ bị loại |
|---|---:|---:|---:|---:|
| `0` – Flex Fare | 3.342.652 | 562.228 | 3.904.880 | **14,40%** |
| `1` – Credit card | 15.383.896 | 115.284 | 15.499.180 | **0,74%** |
| `2` – Cash | 2.504.342 | 102.885 | 2.607.227 | **3,95%** |
| `3` – No charge | 100.417 | 49.304 | 149.721 | **32,93%** |
| `4` – Dispute | 242.144 | 214.526 | 456.670 | **46,98%** |
| `5` – Unknown | 2 | 1 | 3 | 33,33% |

*(Đính chính lại nhận định cũ: nhóm Flex Fare vẫn giữ được **85,60%** số dòng, không phải "phần lớn bị loại"; hai nhóm có tỷ lệ reject cao nhất là Dispute và No charge.)*

---

## 5. Hướng dẫn reload & nghiệm thu trên SQL Server

> **Môi trường đã chuẩn bị:** SQL Server 2022 **Developer Edition** (`PHUHIEU\HIEUMSSQSERVER`), DB `NYCTaxi_DW` đã chuyển sang `D:\SQLData\` (chế độ `RECOVERY SIMPLE`), đủ 16 bảng (`dds`: 9, `meta`: 4, `stg`: 3) và 13/13 cột trên `dds.fact_trip`.

### Bước 1: Reset dữ liệu và trạng thái nạp cũ (chỉ chạy 1 lần trước reload)
```sql
USE NYCTaxi_DW;
GO
DELETE FROM dds.fact_trip;
DELETE FROM stg.yellow_trip;
DELETE FROM stg.yellow_trip_reject;
DELETE FROM meta.etl_load_control WHERE dataset IN ('yellow_trip', 'fact_trip');
GO
```

### Bước 2: Chạy reload đủ 6 kỳ qua Master ETL (PowerShell)
```powershell
.\.venv\Scripts\Activate.ps1
$env:DB_SERVER="localhost\HIEUMSSQSERVER"
$env:DATA_DIR="D:\Hocki7\BI\dw-taxi\data\source"

python scripts/run_master_etl.py --months 2024-01 2024-05 2024-06 2025-01 2025-05 2025-06
```

### Bước 3: Kiểm tra & lưu log/ảnh minh chứng
1. Chạy `sql/05_tests/08_master_period_checks.sql` cho từng kỳ (`2024-01`, `2024-05`, `2024-06`, `2025-01`, `2025-05`, `2025-06`) — kỳ vọng **18/18 PASS** mỗi kỳ (gồm `TC27` và `TC28`).
2. Chạy `sql/05_tests/05_reconcile_checks.sql` — kỳ vọng **8/8 PASS**.
3. Chạy `sql/05_tests/06_reject_statistics.sql` và `sql/05_tests/07_review_staging_yellow_trip.sql` — lưu kết quả thật để đối chiếu với bảng dry-run ở mục 4.2–4.3.
4. Kiểm tra `meta.etl_batch` và `meta.etl_load_control`: đủ 6 kỳ `Success`, `message` ghi `TC27 dedup=0; TC28 keep distance<=0/NULL`.

---

## 6. Checklist đóng task P04 & bàn giao

- [x] Bỏ reject `DISTANCE_LE_ZERO` ở Staging (`TC28`).
- [x] Thêm khử trùng toàn file trên 20 cột nghiệp vụ (`TC27`).
- [x] Đồng bộ `mage_etl/` và `mage_blocks/` (trùng SHA256).
- [x] Cập nhật và chạy PASS unit test (`3/3 OK`).
- [x] Cập nhật SQL kiểm thử/thống kê (`06`, `07`, `08`).
- [x] Dry-run xác minh logic và số liệu trên cả 6 tệp Parquet thật.
- [x] Cập nhật `docs/BaoCao_Phan_Hieu.md` và `README.md`.
- [ ] **Chờ thực hiện:** Reload thật đủ 6 kỳ vào SQL Server và lưu log PASS (`08`, `05`, `06`).
- [ ] **Chờ thực hiện:** Thông báo nhóm cập nhật lại phạm vi **6 kỳ** (thay vì 8 kỳ) trong file phân công/báo cáo chung và kiểm tra diff `sql/03_dds/03_dds_tables.sql` trước khi commit.
- [ ] Bàn giao dữ liệu Staging/DDS cho **Huy** (`P06`, `P15`), **Cường** (`P05`, `P07`, `P08`) và chuyển sang **`P09`** (viết truy vấn yêu cầu cơ bản #1–5, #7–8).

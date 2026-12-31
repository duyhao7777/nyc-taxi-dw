# TÀI LIỆU BÀN GIAO TASK P04 – CẬP NHẬT STAGING THEO TC27 & TC28

* **Hạng mục:** `P04` – Sửa ETL theo quyết định GĐ1 (`TC27`, `TC28`)
* **Người chủ trì:** Nguyễn Phú Hiệu | **Phối hợp:** Huy (kiểm thử), Cường (xác minh nhóm `Invalid` ở DDS)
* **Ngày cập nhật:** 31/12/2026 | **Hạn:** 31/12/2026
* **Phạm vi dữ liệu đã nạp thực tế:** **24 tháng** – `2024-01` → `2025-12` (**89.892.322** dòng nguồn) trên Docker **SQL Server 2022 Developer Edition** + **Mage AI**
* **Trạng thái:** **ĐÃ ĐẠT** trên dữ liệu thật 24 tháng (`06_reject_statistics.sql`, `07_review_staging_yellow_trip.sql` thành công, `48/48 Success` trong `meta.etl_load_control`, `0` lỗi G9 sót lại, `0` nhóm trùng sót lại, `5` dòng trùng bị loại đúng `DUPLICATE_ROW`). *(Còn lưu bổ sung log `05_reconcile_checks.sql` và `08_master_period_checks.sql` nếu nhóm cần đính kèm PDF.)*

---

## 1. Mục tiêu và quyết định nghiệp vụ áp dụng

| Mã | Chính sách trước đây | Chính sách mới đã chốt (GĐ3 / GĐ1) | Cách xử lý trong ETL |
|---|---|---|---|
| **TC27** | Chưa khử trùng bản ghi nghiệp vụ hoàn toàn (chỉ skip nạp lặp theo tháng) | **Khử dòng trùng hoàn toàn** theo GĐ1/G9 | So khớp đủ **20 cột nghiệp vụ** (`BUSINESS_COLS`, loại trừ metadata) **trên toàn bộ tệp tháng** (kể cả trùng xuyên ranh giới chunk 100.000 dòng). Giữ bản ghi đầu tiên; đẩy bản ghi trùng vào `stg.yellow_trip_reject` với mã `DUPLICATE_ROW`. |
| **TC28** | Reject các dòng `trip_distance <= 0` hoặc `NULL` ở Staging (`DISTANCE_LE_ZERO`) | **Giữ lại** trong Staging và ánh xạ vào nhóm **`Invalid`** ở DDS, không reject vì riêng khoảng cách | Bỏ quy tắc `DISTANCE_LE_ZERO` khỏi `process_chunk()`. Chỉ reject nếu vi phạm quy tắc G9 khác hoặc `DUPLICATE_ROW`. Phía DDS (`export_fact_trip.py`) ánh xạ `NULL / <= 0 / > 100 → 'Invalid'`. |

> **Lưu ý về cân bằng đối soát:** Đẩy dòng trùng (`TC27`) vào `stg.yellow_trip_reject` giúp bảo toàn `rows_read = rows_loaded + rows_rejected` và giữ đúng `TC02`, `TC10`, `05_reconcile_checks.sql` và `reconcile()` trong `master_etl.py`.

---

## 2. Danh sách tệp đã chỉnh sửa

| Tệp | Nội dung thay đổi |
|---|---|
| `mage_etl/data_loaders/load_yellow_trip_to_staging.py` | Bỏ rule `DISTANCE_LE_ZERO`; thêm `BUSINESS_COLS` (20 cột), `_find_duplicates()` (khóa băm 128-bit từ 2 hàm `pd.util.hash_pandas_object` 64-bit độc lập, chuẩn hóa `-0.0 → 0.0` và làm tròn 2 chữ số thập phân); thêm `seen_hashes=None` cho `process_chunk()` để khử trùng toàn file; ghi `TC27 dedup=<n>; TC28 keep distance<=0/NULL` vào `meta.etl_batch.message`. |
| `mage_blocks/load_yellow_trip/load_yellow_trip_to_staging.py` | Đồng bộ bản sao trùng khớp byte với `mage_etl/` (SHA256: `19F6416897EB0E2456ED43C069826A8E0CCC89C130E456DB5D29701AF9A62CEA`). |
| `tests/test_master_etl.py` | Cập nhật `test_quality` cho TC28 và thêm `test_dedup_within_and_across_chunks` (trùng trong chunk, xuyên chunk, `-0.0` vs `0.0`, khác metadata, trùng dòng lỗi). |
| `sql/05_tests/08_master_period_checks.sql` | Cập nhật `TC07`; bổ sung `TC27` (`0` trùng trong Staging) và `TC28` (`stg_inv = dds_inv`, `0` reject `DISTANCE_LE_ZERO`). |
| `sql/05_tests/07_review_staging_yellow_trip.sql` | Cập nhật `exp` 6 kỳ đối chiếu; tách `D2` (thống kê `distance` giữ lại) và `D3` (kiểm tra `0` nhóm trùng). |
| `sql/05_tests/06_reject_statistics.sql` | Thay `DISTANCE_LE_ZERO` bằng `DUPLICATE_ROW`; thêm `4b` (`Invalid` TC28) và `4c` (tỷ lệ reject theo `payment_type`). |
| `docs/BaoCao_Phan_Hieu.md` | Cập nhật toàn bộ số liệu thực nghiệm 24 tháng (`2024-01` → `2025-12`). |
| `README.md` | Cập nhật mục 10.2 theo quy tắc `TC27`/`TC28`. |

---

## 3. Chi tiết kỹ thuật khử trùng toàn file (`TC27`)

* **Tập cột so sánh (`BUSINESS_COLS`, 20 cột):** `vendor_id`, `pickup_datetime`, `dropoff_datetime`, `passenger_count`, `trip_distance`, `rate_code_id`, `store_and_fwd_flag`, `pu_location_id`, `do_location_id`, `payment_type`, `fare_amount`, `extra`, `mta_tax`, `tip_amount`, `tolls_amount`, `improvement_surcharge`, `total_amount`, `congestion_surcharge`, `airport_fee`, `cbd_congestion_fee`.
* **Chuẩn hóa trước khi băm:** phụ phí thiếu điền `0.0`; số thực ép `float64`, làm tròn 2 chữ số, `-0.0 → 0.0`; số nguyên ép nullable `Int16`/`Int32`; `store_and_fwd_flag` trim + upper + 1 ký tự (`None` nếu rỗng).
* **Thuật toán:** Băm 2 `hash_key` 64-bit độc lập ghép thành khóa 128-bit `(h1 << 64) | h2`, lưu trong `seen_hashes = set()` theo từng tệp tháng và giải phóng bằng `del seen_hashes` khi sang tệp tiếp theo.

---

## 4. Kết quả kiểm chứng thực tế trên SQL Server (24 tháng — 30–31/12/2026)

### 4.1. Tổng hợp từ `06_reject_statistics.sql` và `07_review_staging_yellow_trip.sql`
* **Unit test Python:** `Ran 3 tests in 0.153s — OK`.
* **Cấu trúc bảng (`07`):** `stg.yellow_trip` **25 cột**, `stg.yellow_trip_reject` **26 cột** (`51 dong`).
* **Tổng dòng toàn kho (24 tháng):**
  * **Nguồn đọc (`rows_read`):** **`89.892.322`**
  * **Hợp lệ (`stg.yellow_trip`):** **`85.743.992`** (`95,39%`)
  * **Bị loại (`stg.yellow_trip_reject`):** **`4.148.330`** (**`4,61%`**)
  * **Cân bằng:** `85.743.992 + 4.148.330 = 89.892.322` (**khớp 100%**).
* **Đối soát theo năm:**
  * **2024:** `41.169.720` đọc | `40.421.702` hợp lệ | `748.018` reject (**`1,82%`**) | `4` trùng | `709.906` vào `Invalid`.
  * **2025:** `48.722.602` đọc | `45.322.290` hợp lệ | `3.400.312` reject (**`6,98%`**) | `1` trùng | `1.142.736` vào `Invalid`.
* **Kiểm tra `TC27` (khử trùng):**
  * Bắt được đúng **`5` dòng trùng hoàn toàn** trên dữ liệu thật: `2024-02` (**1**, `batch_id=6`), `2024-07` (**1**, `batch_id=26`), `2024-10` (**2**, `batch_id=38`), `2025-07` (**1**, `batch_id=76`).
  * Mục `D3` trong `07_review_staging_yellow_trip.sql`: **`0 dong`** (không còn nhóm trùng nào trong `85.743.992` dòng Staging).
* **Kiểm tra `TC28` (giữ `distance <= 0 / NULL`):**
  * **0** dòng `DISTANCE_LE_ZERO` trong `stg.yellow_trip_reject`.
  * Đã giữ lại **`1.848.960`** dòng `distance <= 0` và **`3.682`** dòng `distance > 100` (`distance NULL = 0`, `distance < 0 = 0`) → tổng **`1.852.642`** dòng vào nhóm `Invalid` ở DDS (`2,16%` tổng dòng hợp lệ).
* **Kiểm tra lỗi G9 còn sót (Mục D của `07`):** `dropoff_le_pickup = 0`, `over_24h = 0`, `fare_negative = 0`, `total_negative = 0`, `total_gt_1000 = 0`, `null_datetime = 0`.
* **Kiểm tra `meta.etl_load_control` (Mục J của `07`):** **`48/48 Success`** (24 `yellow_trip` + 24 `fact_trip`).
* **Kiểm tra `null_passenger_rows` (Mục E của `07`):** **`13.525.295`** dòng Flex Fare hợp lệ được giữ nguyên (khớp đúng `payment_type = 0` hợp lệ ở log `06`).
* **Ghi chú retry thực tế:** `batch_id = 58` (`2025-03`, `Running`, **`rows_in_stg = 0`**) bị ngắt lúc `18:45:30`; `batch_id = 60` chạy lại lúc `18:46:27` đạt `Success` sạch, không gây trùng dữ liệu.

### 4.2. Phân rã lý do reject & tỷ lệ theo `payment_type` (24 tháng)
* **Tổ hợp `reject_reason` chính:**
  * `NEGATIVE_FARE`: `2.004.260` (`48,31%`)
  * `NEGATIVE_FARE;INVALID_TOTAL_AMOUNT`: `1.575.095` (`37,97%`)
  * `DROPOFF_LE_PICKUP`: `559.525` (`13,49%`)
  * `INVALID_TOTAL_AMOUNT`: `7.940` (`0,19%`)
  * `OUT_OF_PERIOD`: `628` (`0,02%`) | `DURATION_EXCEEDS_24H`: `565` (`0,01%`)
  * `DUPLICATE_ROW`: `5` (`0,00%`) | Các tổ hợp đa lỗi khác: `312` (`0,01%`)
* **Đếm theo quy tắc đơn (có trùng đếm khi 1 dòng nhiều lỗi):** `NEGATIVE_FARE` = `3.579.644`, `INVALID_TOTAL_AMOUNT` = `1.583.193`, `DROPOFF_LE_PICKUP` = `559.814`, `OUT_OF_PERIOD` = `634`, `DURATION_EXCEEDS_24H` = `582`, `DUPLICATE_ROW` = `5`.
* **Tỷ lệ reject theo `payment_type`:**

| `payment_type` | Hợp lệ | Bị loại | Tổng | Tỷ lệ bị loại |
|---|---:|---:|---:|---:|
| `1` – Credit card | 61.037.241 | 468.918 | 61.506.159 | **0,76%** |
| `0` – Flex Fare | 13.525.295 | 2.177.831 | 15.703.126 | **13,87%** |
| `2` – Cash | 9.775.548 | 418.885 | 10.194.433 | **4,11%** |
| `4` – Dispute | 1.002.942 | 885.765 | 1.888.707 | **46,90%** |
| `3` – No charge | 402.964 | 196.926 | 599.890 | **32,83%** |
| `5` – Unknown | 2 | 5 | 7 | 71,43% |

*(Chi tiết bảng đủ 24 tháng xem ở mục 2.5.1 trong [BaoCao_Phan_Hieu.md](file:///d:/Hocki7/BI/dw-taxi/docs/BaoCao_Phan_Hieu.md).)*

---

## 5. Checklist đóng task P04 & bàn giao

- [x] Bỏ reject `DISTANCE_LE_ZERO` ở Staging (`TC28`).
- [x] Thêm khử trùng toàn file trên 20 cột nghiệp vụ (`TC27`).
- [x] Đồng bộ `mage_etl/` và `mage_blocks/` (trùng SHA256).
- [x] Cập nhật và chạy PASS unit test (`3/3 OK`).
- [x] Cập nhật SQL kiểm thử/thống kê (`06`, `07`, `08`).
- [x] Nạp thật **24 tháng (`2024-01` → `2025-12`)** trên Docker SQL Server 2022 Developer (`48/48 Success` trong `meta.etl_load_control`).
- [x] Chạy và xác nhận `06_reject_statistics.sql` + `07_review_staging_yellow_trip.sql` (`TC27`: 5 dòng trùng bắt được, 0 nhóm trùng còn sót; `TC28`: 1.852.642 dòng giữ lại vào `Invalid`, 0 `DISTANCE_LE_ZERO`).
- [x] Cập nhật số liệu thật 24 tháng vào [BaoCao_Phan_Hieu.md](file:///d:/Hocki7/BI/dw-taxi/docs/BaoCao_Phan_Hieu.md) và tài liệu này.
- [ ] Lưu bổ sung log `05_reconcile_checks.sql` (8/8 PASS toàn kho) và `09_basic_requirements.sql` (`P09`) để đính kèm báo cáo PDF (`P17`).
- [ ] Bàn giao kết quả `P04` cho **Huy** (`P06`, `P15`) và **Cường** (`P05`, `P07`, `P08`).

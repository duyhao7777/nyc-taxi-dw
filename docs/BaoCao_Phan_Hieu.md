# 2. SOURCE → STAGING: YELLOW TAXI TRIP
*(Người thực hiện: Nguyễn Phú Hiệu — cập nhật theo kết quả thực nghiệm thật 24 tháng `2024-01` → `2025-12`, chính sách GĐ3: TC27 & TC28)*

### 2.1. Mục tiêu và Phạm vi Dữ liệu Đầu vào
* **Mục tiêu:** Xây dựng vùng đệm trung gian (Staging) tiếp nhận dữ liệu Parquet từ TLC, chuẩn hóa schema đa năm, khử trùng bản ghi nghiệp vụ, thực thi cổng kiểm soát chất lượng dữ liệu (Data Quality Gate) và bảo toàn các bản ghi lỗi phục vụ kiểm toán.
* **Đầu vào:** **24 tệp Parquet** thuộc hai năm đầy đủ **`2024-01` → `2025-12`**, tổng cộng **89.892.322 bản ghi** (2024 có 19 cột; 2025 có 20 cột, bổ sung `cbd_congestion_fee`).
* **Lý do lựa chọn phạm vi (Quyết định G7 - Mục I):**
  * Giai đoạn 2009–2014 bị loại trừ do chỉ lưu tọa độ GPS rời rạc (`Start_Lon/Lat`, `End_Lon/Lat`), chưa có mã vùng; ánh xạ sang 265 Taxi Zones qua Point-in-Polygon tốn tài nguyên và dễ sai số biên.
  * Từ 2015 trở đi, TLC chuẩn hóa sang 265 Taxi Zones (`PULocationID`, `DOLocationID`). Bộ 24 tháng `2024–2025` cho phép kiểm chứng thích ứng schema đa năm (`cbd_congestion_fee`), phân tích đầy đủ xu hướng mùa vụ, MoM và YoY giữa hai năm liền kề.

---

### 2.2. Thiết kế Bảng Staging (`sql/02_staging/02_stg_yellow_trip.sql`)

Hệ thống thiết kế hai bảng chuyên biệt trong schema `stg`:
* **`stg.yellow_trip` (Dữ liệu hợp lệ — 25 cột):**
  * *Kiểu dữ liệu số thực tiền tệ:* Dùng `DECIMAL(10,2)` cho 11 cột tiền tệ và cự ly để thống nhất 2 chữ số thập phân. Trong SQL Server, cả `DECIMAL(10,2)` và `DECIMAL(18,2)` đều thuộc nhóm precision 10–19 nên **đều chiếm 9 bytes/cột** (không giảm dung lượng lưu trữ so với `DECIMAL(18,2)`).
  * *Thích ứng Schema (Schema Evolution):* Các phụ phí mới (`congestion_surcharge`, `airport_fee`, `cbd_congestion_fee`) được đặt `DEFAULT 0.0`, tự động bù giá trị khi nạp các năm cũ chưa có trường này.
  * *Khóa và chỉ mục:* Tạo khóa tự tăng `stg_trip_id BIGINT IDENTITY(1,1)` và non-clustered index trên `(batch_id)`, `(pickup_datetime)`.
* **`stg.yellow_trip_reject` (Lưu vết kiểm toán lỗi — 26 cột):** Giữ nguyên cấu trúc chuyến đi vi phạm, bổ sung cột `reject_reason VARCHAR(255) NOT NULL` lưu mã lỗi và `rejected_at DATETIME2 NOT NULL`.
* **Cột truy vết (Data Lineage):** Cả hai bảng đều lưu `batch_id INT` (tham chiếu `meta.etl_batch`), `source_file VARCHAR(255)` và `source_row_number BIGINT` (vị trí dòng gốc từ 0 đến $N-1$) để truy vết ngược nguồn.
* **Vì sao có bảng Reject:** Thay vì loại bỏ âm thầm (silent drop), bảng reject đảm bảo nguyên tắc bảo toàn dữ liệu và phục vụ đối soát: $\text{rows\_read} = \text{rows\_loaded} + \text{rows\_rejected}$.

---

### 2.3. Quy trình Xử lý ETL và Sơ đồ Luồng

Pipeline `load_yellow_trip` triển khai kỹ thuật **Streaming Chunking** tuần tự trên Docker (**SQL Server 2022 Developer Edition** + **Mage AI**, mục 12 [README.md](file:///d:/Hocki7/BI/dw-taxi/README.md)):

```mermaid
flowchart TD
    A["Tệp Parquet Nguồn (data/source/)"] --> B{"Kiểm tra Idempotency<br>is_period_loaded()"}
    B -- "Đã nạp" --> C["Bỏ qua (Skip)"]
    B -- "Chưa nạp" --> D["Khởi tạo Batch: start_batch()<br>Xóa dữ liệu cũ của source_file"]
    D --> E["Đọc theo khối (PyArrow chunk_size = 100,000)"]
    E --> F["Chuẩn hóa tên cột snake_case, ép kiểu, bù 0.0, chuẩn hóa -0.0"]
    F --> G["Kiểm tra G9 + Khử trùng toàn file (TC27)<br>Giữ distance <= 0/NULL (TC28)"]
    G --> H{"Hợp lệ?"}
    H -- "PASS" --> I["Nạp stg.yellow_trip"]
    H -- "FAIL" --> J["Nạp stg.yellow_trip_reject (kèm reject_reason)"]
    I --> K{"Còn khối tiếp?"}
    J --> K
    K -- "Còn" --> E
    K -- "Hết" --> L["Ghi Metadata: end_batch()<br>mark_period_loaded(Success)"]
```

1. **Đọc theo khối (100.000 dòng):** Dùng `pyarrow.parquet.ParquetFile.iter_batches(batch_size=100_000)` để giảm áp lực RAM và tránh nạp toàn bộ tệp cùng lúc.
2. **Chuẩn hóa & Làm sạch:** Đổi tên sang `snake_case`, ép kiểu số nguyên nullable (`Int16`, `Int32`), làm tròn 2 chữ số thập phân (chuẩn hóa `-0.0` → `0.0`), điền `0.0` cho phụ phí thiếu, kiểm tra các quy tắc làm sạch bằng vector hóa numpy/pandas.
3. **Khử trùng toàn file (`TC27`):** Dùng hai hàm băm 64-bit độc lập (`pd.util.hash_pandas_object`) trên 20 cột nghiệp vụ đã chuẩn hóa, ghép thành khóa 128-bit lưu trong một `set` theo từng tệp tháng để phát hiện trùng **xuyên suốt ranh giới chunk**; giữ bản ghi đầu tiên, đẩy bản ghi trùng vào `stg.yellow_trip_reject` với mã `DUPLICATE_ROW`.
4. **Nạp phân luồng:** Nạp dòng hợp lệ vào `stg.yellow_trip` và dòng lỗi vào `stg.yellow_trip_reject` qua cơ chế bulk insert `fast_executemany`.
5. **Metadata & Idempotency:** Ghi nhận `rows_read`, `rows_loaded`, `rows_rejected` vào `meta.etl_batch` (kèm `TC27 dedup=<n>; TC28 keep distance<=0/NULL` trong `message`). Tự động bỏ qua tệp đã nạp thành công qua `is_period_loaded()`.

---

### 2.4. Bảng Quy tắc Làm sạch Dữ liệu (đã chốt theo GĐ1 / TC27 / TC28)

Các lỗi vi phạm được gắn mã độc lập; bản ghi phạm nhiều lỗi được nối bằng dấu `;`:

| Mã lỗi (`reject_reason`) | Điều kiện kiểm tra | Ý nghĩa nghiệp vụ | Ghi chú |
|---|---|---|---|
| `INVALID_DATETIME` | `pickup` hoặc `dropoff` bị `NULL` | Thiếu mốc thời gian | Không đủ khóa ngoại ánh xạ `dim_date` / `dim_time`. |
| `DROPOFF_LE_PICKUP` | `dropoff <= pickup` | Giờ trả trước hoặc bằng giờ đón | Lỗi đồng hồ GPS hoặc hủy cuốc ngay khi mở. |
| `DURATION_EXCEEDS_24H` | `(dropoff - pickup) > 24h` | Thời lượng chuyến đi phi thực tế | Taxi nội thành quá 24 giờ do quên tắt đồng hồ. |
| `OUT_OF_PERIOD` | `pickup` ngoài tháng nạp | Lạc kỳ thu thập dữ liệu | Bản ghi lệch tháng so với tệp nguồn. |
| `NEGATIVE_FARE` | `fare_amount < 0` | Tiền cước âm | Giao dịch hoàn tiền, tranh chấp hoặc điều chỉnh. |
| `INVALID_TOTAL_AMOUNT` | `total_amount < 0` hoặc `> 1000` | Tổng tiền âm hoặc vượt 1.000 USD | Ngưỡng 1.000 USD theo quyết định G9. |
| `DUPLICATE_ROW` | Trùng hoàn toàn 20 cột nghiệp vụ (`TC27`) | Dòng trùng lặp trong cùng tệp tháng | Giữ dòng đầu tiên; đẩy dòng trùng sau vào reject. |

**Quy tắc GIỮ LẠI ở Staging (không reject — `TC28`, `G3`, `G5`):**
* `trip_distance <= 0`, `NULL` hoặc `> 100`: **không reject** ở Staging vì riêng lý do khoảng cách; được giữ lại và ánh xạ vào nhóm **`Invalid`** của `dds.dim_distance_band`.
* `passenger_count` bằng `NULL`, `0` hoặc `> 6`: giữ lại và ánh xạ vào nhóm **`Unknown`** của `dds.dim_passenger_group`.

---

### 2.5. Số liệu Thực nghiệm Đã Kiểm chứng (24 tháng trên SQL Server — `30–31/12/2026`)

Nguồn số liệu: kết quả chạy thật `sql/05_tests/06_reject_statistics.sql` và `sql/05_tests/07_review_staging_yellow_trip.sql` trên container `sql-taxi` (`NYCTaxi_DW`, **2 batch thành công mỗi script**).

#### 2.5.1. Tổng quan theo năm và chi tiết từng tháng

| Năm | Số dòng đọc | Hợp lệ (`stg.yellow_trip`) | Bị loại (`reject`) | Tỷ lệ loại | Trùng (`TC27`) | Giữ lại → `Invalid` (`TC28`) |
|:---:|---:|---:|---:|---:|---:|---:|
| **2024** (12 tháng) | 41.169.720 | 40.421.702 | 748.018 | **1,82%** | 4 | 709.906 |
| **2025** (12 tháng) | 48.722.602 | 45.322.290 | 3.400.312 | **6,98%** | 1 | 1.142.736 |
| **TỔNG (24 tháng)** | **89.892.322** | **85.743.992** *(95,39%)* | **4.148.330** | **4,61%** | **5** | **1.852.642** *(2,16% hợp lệ)* |

| Kỳ | Đọc nguồn | Hợp lệ | Bị loại | Tỷ lệ loại | Trùng (`DUPLICATE_ROW`) | `distance <= 0` | `distance > 100` | Tổng vào `Invalid` |
|:---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `2024-01` | 2.964.624 | 2.926.157 | 38.467 | 1,30% | 0 | 56.190 | 55 | 56.245 |
| `2024-02` | 3.007.526 | 2.965.962 | 41.564 | 1,38% | 1 | 64.185 | 69 | 64.254 |
| `2024-03` | 3.582.628 | 3.522.857 | 59.771 | 1,67% | 0 | 82.315 | 117 | 82.432 |
| `2024-04` | 3.514.289 | 3.455.434 | 58.855 | 1,67% | 0 | 40.665 | 141 | 40.806 |
| `2024-05` | 3.723.833 | 3.662.499 | 61.334 | 1,65% | 0 | 44.242 | 141 | 44.383 |
| `2024-06` | 3.539.193 | 3.476.070 | 63.123 | 1,78% | 0 | 47.338 | 157 | 47.495 |
| `2024-07` | 3.076.903 | 3.016.916 | 59.987 | 1,95% | 1 | 42.643 | 138 | 42.781 |
| `2024-08` | 2.979.183 | 2.919.639 | 59.544 | 2,00% | 0 | 51.957 | 140 | 52.097 |
| `2024-09` | 3.633.030 | 3.558.375 | 74.655 | 2,05% | 0 | 73.958 | 156 | 74.114 |
| `2024-10` | 3.833.771 | 3.757.026 | 76.745 | 2,00% | 2 | 74.664 | 120 | 74.784 |
| `2024-11` | 3.646.369 | 3.572.689 | 73.680 | 2,02% | 0 | 62.219 | 132 | 62.351 |
| `2024-12` | 3.668.371 | 3.588.078 | 80.293 | 2,19% | 0 | 68.520 | 118 | 68.638 |
| `2025-01` | 3.475.226 | 3.328.705 | 146.521 | 4,22% | 0 | 75.636 | 136 | 75.772 |
| `2025-02` | 3.577.543 | 3.389.292 | 188.251 | 5,26% | 0 | 82.430 | 140 | 82.570 |
| `2025-03` | 4.145.257 | 3.913.792 | 231.465 | 5,58% | 0 | 86.034 | 166 | 86.200 |
| `2025-04` | 3.970.553 | 3.748.737 | 221.816 | 5,59% | 0 | 75.960 | 261 | 76.221 |
| `2025-05` | 4.591.845 | 4.201.731 | 390.114 | 8,50% | 0 | 108.268 | 296 | 108.564 |
| `2025-06` | 4.322.960 | 3.978.291 | 344.669 | 7,97% | 0 | 107.867 | 186 | 108.053 |
| `2025-07` | 3.898.963 | 3.595.488 | 303.475 | 7,78% | 1 | 99.937 | 203 | 100.140 |
| `2025-08` | 3.574.091 | 3.264.764 | 309.327 | 8,65% | 0 | 83.099 | 166 | 83.265 |
| `2025-09` | 4.251.015 | 3.940.700 | 310.315 | 7,30% | 0 | 101.426 | 160 | 101.586 |
| `2025-10` | 4.428.699 | 4.038.980 | 389.719 | 8,80% | 0 | 93.842 | 155 | 93.997 |
| `2025-11` | 4.181.444 | 3.723.770 | 457.674 | 10,95% | 0 | 78.626 | 141 | 78.767 |
| `2025-12` | 4.305.006 | 4.198.040 | 106.966 | 2,48% | 0 | 146.939 | 188 | 147.127 |

*(Ghi chú kiểm toán: trong cả 24 tháng `distance NULL = 0` và `distance < 0 = 0` ở Staging; kiểm tra mục D của `07_review_staging_yellow_trip.sql` cho kết quả **0 lỗi G9** còn sót; mục D3 trả **0 nhóm trùng hoàn toàn**; `meta.etl_load_control` đủ **48/48 `Success`** — 24 `yellow_trip` + 24 `fact_trip`. Riêng `batch_id = 58` của `2025-03` ở trạng thái `Running` với `0` dòng trong Staging là lần chạy bị ngắt lúc `18:45:30`, sau đó `batch_id = 60` tự retry thành công lúc `18:46:27` và không gây trùng dữ liệu.)*

#### 2.5.2. Phân rã lý do reject và tỷ lệ theo hình thức thanh toán (24 tháng)

* **Tổ hợp lý do reject chính** (tổng 4.148.330 dòng, cộng lại đúng 100%):
  * `NEGATIVE_FARE`: **2.004.260** (48,31%)
  * `NEGATIVE_FARE;INVALID_TOTAL_AMOUNT`: **1.575.095** (37,97%)
  * `DROPOFF_LE_PICKUP`: **559.525** (13,49%)
  * `INVALID_TOTAL_AMOUNT`: **7.940** (0,19%)
  * `OUT_OF_PERIOD`: **628** (0,02%) | `DURATION_EXCEEDS_24H`: **565** (0,01%)
  * `DUPLICATE_ROW`: **5** (0,00% — phát hiện tại `2024-02`: 1, `2024-07`: 1, `2024-10`: 2, `2025-07`: 1)
  * Các tổ hợp đa lỗi còn lại: **312** (0,01%)
* **Đếm theo từng quy tắc đơn** (1 dòng vi phạm nhiều lỗi được đếm ở từng quy tắc): `NEGATIVE_FARE` = **3.579.644**, `INVALID_TOTAL_AMOUNT` = **1.583.193**, `DROPOFF_LE_PICKUP` = **559.814**, `OUT_OF_PERIOD` = **634**, `DURATION_EXCEEDS_24H` = **582**, `DUPLICATE_ROW` = **5**. Không còn mã `DISTANCE_LE_ZERO`.
* **Biến động theo năm:** Tỷ lệ reject năm **2025 (`6,98%`)** cao gấp **~3,8 lần** năm **2024 (`1,82%`)**, đạt đỉnh ở **`2025-11` (`10,95%`)** rồi giảm mạnh xuống **`2,48%`** ở **`2025-12`**.
* **Phân tích theo `payment_type` (24 tháng):**

| `payment_type` | Hợp lệ | Bị loại | Tổng | Tỷ lệ bị loại |
|---|---:|---:|---:|---:|
| `1` – Credit card | 61.037.241 | 468.918 | 61.506.159 | **0,76%** |
| `0` – Flex Fare | 13.525.295 | 2.177.831 | 15.703.126 | **13,87%** |
| `2` – Cash | 9.775.548 | 418.885 | 10.194.433 | **4,11%** |
| `4` – Dispute | 1.002.942 | 885.765 | 1.888.707 | **46,90%** |
| `3` – No charge | 402.964 | 196.926 | 599.890 | **32,83%** |
| `5` – Unknown | 2 | 5 | 7 | 71,43% |

* **Nhận xét & hệ quả BI:** Nhóm **Flex Fare (`payment_type = 0`)** có tỷ lệ bị reject cao hơn rõ rệt so với Credit card (`0,76%`) và Cash (`4,11%`), nhưng vẫn **giữ lại 86,13% (13.525.295 chuyến)** trong Staging/DDS (khớp đúng `null_passenger_rows = 13.525.295` ở mục E của `07_review_staging_yellow_trip.sql`). Hai nhóm có tỷ lệ bị loại cao nhất trong các nhóm lớn là **Dispute (`46,90%`)** và **No charge (`32,83%`)** do bản chất liên quan đến tranh chấp/hoàn tiền/không thu phí. Khi phân tích cơ cấu doanh thu và số chuyến theo hình thức thanh toán trên Power BI, cần ghi chú rõ tỷ lệ lọc của từng nhóm để diễn giải chính xác.

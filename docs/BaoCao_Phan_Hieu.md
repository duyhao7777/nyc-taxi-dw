# 2. SOURCE → STAGING: YELLOW TAXI TRIP
*(Người thực hiện: Nguyễn Phú Hiệu — đã cập nhật theo chính sách GĐ3: TC27, TC28 và phạm vi 6 kỳ)*

### 2.1. Mục tiêu và Phạm vi Dữ liệu Đầu vào
* **Mục tiêu:** Xây dựng vùng đệm trung gian (Staging) tiếp nhận dữ liệu Parquet từ TLC, chuẩn hóa schema đa năm, khử trùng bản ghi nghiệp vụ, thực thi cổng kiểm soát chất lượng dữ liệu (Data Quality Gate) và bảo toàn các bản ghi lỗi phục vụ kiểm toán.
* **Đầu vào:** 6 tệp Parquet thuộc các tháng **1, 5, 6 của năm 2024 và 2025** (`2024-01`, `2024-05`, `2024-06`, `2025-01`, `2025-05`, `2025-06`), tổng cộng **22.617.681 bản ghi** (2024 có 19 cột; 2025 có 20 cột, bổ sung `cbd_congestion_fee`).
* **Lý do lựa chọn phạm vi (Quyết định G7 - Mục I):**
  * Giai đoạn 2009–2014 bị loại trừ do chỉ lưu tọa độ GPS rời rạc (`Start_Lon/Lat`, `End_Lon/Lat`), chưa có mã vùng; ánh xạ sang 265 Taxi Zones qua Point-in-Polygon tốn tài nguyên và dễ sai số biên.
  * Từ 2015 trở đi, TLC chuẩn hóa sang 265 Taxi Zones (`PULocationID`, `DOLocationID`). Bộ 6 kỳ `01, 05, 06` của `2024–2025` cho phép kiểm chứng thích ứng schema đa năm (`cbd_congestion_fee`), so sánh tháng 5–6 và so sánh cùng kỳ (YoY).

---

### 2.2. Thiết kế Bảng Staging (`sql/02_staging/02_stg_yellow_trip.sql`)

Hệ thống thiết kế hai bảng chuyên biệt trong schema `stg`:
* **`stg.yellow_trip` (Dữ liệu hợp lệ):**
  * *Kiểu dữ liệu số thực tiền tệ:* Dùng `DECIMAL(10,2)` cho 11 cột tiền tệ và cự ly để thống nhất 2 chữ số thập phân. Trong SQL Server, cả `DECIMAL(10,2)` và `DECIMAL(18,2)` đều thuộc nhóm precision 10–19 nên **đều chiếm 9 bytes/cột** (không giảm dung lượng lưu trữ so với `DECIMAL(18,2)`).
  * *Thích ứng Schema (Schema Evolution):* Các phụ phí mới (`congestion_surcharge`, `airport_fee`, `cbd_congestion_fee`) được đặt `DEFAULT 0.0`, tự động bù giá trị khi nạp các năm cũ chưa có trường này.
  * *Khóa và chỉ mục:* Tạo khóa tự tăng `stg_trip_id BIGINT IDENTITY(1,1)` và non-clustered index trên `(batch_id)`, `(pickup_datetime)`.
* **`stg.yellow_trip_reject` (Lưu vết kiểm toán lỗi):** Giữ nguyên cấu trúc chuyến đi vi phạm, bổ sung cột `reject_reason VARCHAR(255)` lưu mã lỗi và `rejected_at DATETIME2`.
* **Cột truy vết (Data Lineage):** Cả hai bảng đều lưu `batch_id` (tham chiếu `meta.etl_batch`), `source_file` (tên tệp Parquet) và `source_row_number` (vị trí dòng gốc từ 0 đến $N-1$) để truy vết ngược nguồn.
* **Vì sao có bảng Reject:** Thay vì loại bỏ âm thầm (silent drop), bảng reject đảm bảo nguyên tắc bảo toàn dữ liệu và phục vụ đối soát: $\text{rows\_read} = \text{rows\_loaded} + \text{rows\_rejected}$.

---

### 2.3. Quy trình Xử lý ETL và Sơ đồ Luồng

Pipeline `load_yellow_trip` triển khai kỹ thuật **Streaming Chunking** tuần tự:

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
3. **Khử trùng toàn file (TC27):** Dùng hai hàm băm 64-bit độc lập (`pd.util.hash_pandas_object`) trên 20 cột nghiệp vụ đã chuẩn hóa, ghép thành khóa 128-bit lưu trong một `set` theo từng tệp tháng để phát hiện trùng **xuyên suốt ranh giới chunk**; giữ lại bản ghi đầu tiên, đẩy bản ghi trùng vào `stg.yellow_trip_reject` với mã `DUPLICATE_ROW`.
4. **Nạp phân luồng:** Nạp dòng hợp lệ vào `stg.yellow_trip` và dòng lỗi vào `stg.yellow_trip_reject` qua cơ chế bulk insert `fast_executemany`.
5. **Metadata & Idempotency:** Ghi nhận `rows_read`, `rows_loaded`, `rows_rejected` vào `meta.etl_batch` (kèm thống kê `TC27 dedup` trong `message`). Tự động bỏ qua tệp đã nạp thành công qua `is_period_loaded()`.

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
| `DUPLICATE_ROW` | Trùng hoàn toàn 20 cột nghiệp vụ (TC27) | Dòng trùng lặp trong cùng tệp tháng | Giữ dòng đầu tiên; đẩy dòng trùng sau vào reject. |

**Quy tắc GIỮ LẠI ở Staging (không reject — TC28, G3, G5):**
* `trip_distance <= 0`, `NULL` hoặc `> 100`: **không reject** ở Staging vì riêng lý do khoảng cách; được giữ lại và ánh xạ vào nhóm **`Invalid`** của `dds.dim_distance_band` (trong `export_fact_trip.py`).
* `passenger_count` bằng `NULL`, `0` hoặc `> 6`: giữ lại và ánh xạ vào nhóm **`Unknown`** của `dds.dim_passenger_group`.

---

### 2.5. Số liệu Kiểm chứng và Đánh giá Chất lượng Nguồn (6 kỳ — chính sách TC27/TC28)

#### 2.5.1. Số liệu theo từng kỳ *(kết quả dry-run `process_chunk` ngày 29/12/2026 trên 6 tệp Parquet thật; cần đối chiếu xác nhận lại bằng log SQL Server sau khi reload và chạy `08_master_period_checks.sql`)*

| Kỳ | Số dòng đọc | Hợp lệ (`stg.yellow_trip`) | Bị loại (`reject`) | Tỷ lệ loại | Trùng (`DUPLICATE_ROW`) | Giữ lại → `Invalid` (`distance`) | Tổng `total_amount` (USD) |
|:---:|---:|---:|---:|---:|---:|---:|---:|
| **2024-01** | 2.964.624 | 2.926.157 | 38.467 | 1,30% | 0 | 56.245 | 80.297.643,19 |
| **2024-05** | 3.723.833 | 3.662.499 | 61.334 | 1,65% | 0 | 44.383 | 106.569.640,54 |
| **2024-06** | 3.539.193 | 3.476.070 | 63.123 | 1,78% | 0 | 47.495 | 100.117.093,73 |
| **2025-01** | 3.475.226 | 3.328.705 | 146.521 | 4,22% | 0 | 75.772 | 89.420.985,46 |
| **2025-05** | 4.591.845 | 4.201.731 | 390.114 | 8,50% | 0 | 108.564 | 123.311.950,17 |
| **2025-06** | 4.322.960 | 3.978.291 | 344.669 | 7,97% | 0 | 108.053 | 117.563.335,72 |
| **TỔNG** | **22.617.681** | **21.573.453** | **1.044.228** | **4,62%** | **0** | **440.512** | **617.280.648,81** |

* **Kiểm chứng TC27:** Toàn bộ 6 tệp nguồn không phát hiện bản ghi trùng hoàn toàn trên 20 cột nghiệp vụ sau chuẩn hóa (`dup = 0`); unit test `test_dedup_within_and_across_chunks` xác minh cơ chế khử trùng hoạt động đúng cả trong 1 chunk lẫn xuyên ranh giới chunk.
* **Tác động TC28:** Riêng trên 2 tháng `2024-01` và `2025-01`, so với chính sách cũ có reject `DISTANCE_LE_ZERO`, số dòng hợp lệ tăng thêm **56.190** (`2024-01`: 2.869.967 → 2.926.157) và **75.636** (`2025-01`: 3.253.069 → 3.328.705). Toàn bộ **440.512** chuyến `distance <= 0 / NULL / > 100` trên 6 kỳ được giữ lại và đưa vào nhóm `Invalid` ở DDS.

#### 2.5.2. Phân rã lý do reject và tỷ lệ theo hình thức thanh toán (6 kỳ)

* **Các tổ hợp lý do reject chính** (tổng 1.044.228 dòng):
  * `NEGATIVE_FARE`: **522.756** (50,06%)
  * `NEGATIVE_FARE;INVALID_TOTAL_AMOUNT`: **381.198** (36,51%)
  * `DROPOFF_LE_PICKUP`: **138.003** (13,22%)
  * `INVALID_TOTAL_AMOUNT`: **1.926** (0,18%)
  * `OUT_OF_PERIOD`: **165** (0,02%) và `DURATION_EXCEEDS_24H`: **111** (0,01%)
* **Biến động theo năm:** Tỷ lệ reject năm 2025 (`4,22%` – `8,50%`) cao hơn hẳn năm 2024 (`1,30%` – `1,78%`), chủ yếu do sự gia tăng các giao dịch `NEGATIVE_FARE` và `DROPOFF_LE_PICKUP`.
* **Phân tích theo `payment_type` (số liệu thực tế từ 6 kỳ):**

| `payment_type` | Hợp lệ | Bị loại | Tổng | Tỷ lệ bị loại |
|---|---:|---:|---:|---:|
| `0` – Flex Fare | 3.342.652 | 562.228 | 3.904.880 | **14,40%** |
| `1` – Credit card | 15.383.896 | 115.284 | 15.499.180 | **0,74%** |
| `2` – Cash | 2.504.342 | 102.885 | 2.607.227 | **3,95%** |
| `3` – No charge | 100.417 | 49.304 | 149.721 | **32,93%** |
| `4` – Dispute | 242.144 | 214.526 | 456.670 | **46,98%** |
| `5` – Unknown | 2 | 1 | 3 | 33,33% |

* **Nhận xét & hệ quả BI:** Nhóm **Flex Fare (`payment_type = 0`)** có tỷ lệ bị reject cao hơn rõ rệt so với Credit card (`0,74%`) và Cash (`3,95%`), nhưng vẫn **giữ lại 85,60% (3.342.652 chuyến)** trong Staging/DDS (không phải *"phần lớn bị loại"*). Hai nhóm có tỷ lệ bị loại cao nhất là **Dispute (`46,98%`)** và **No charge (`32,93%`)** do bản chất liên quan đến tranh chấp/hoàn tiền/không thu phí. Khi phân tích cơ cấu doanh thu và số chuyến theo hình thức thanh toán trên Power BI, cần ghi chú rõ tỷ lệ lọc của từng nhóm để diễn giải chính xác.

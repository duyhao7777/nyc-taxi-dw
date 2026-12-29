# 2. SOURCE → STAGING: YELLOW TAXI TRIP
*(Người thực hiện: Nguyễn Phú Hiệu)*

### 2.1. Mục tiêu và Phạm vi Dữ liệu Đầu vào
* **Mục tiêu:** Xây dựng vùng đệm trung gian (Staging) để tiếp nhận dữ liệu Parquet từ TLC, chuẩn hóa schema đa năm, thực hiện kiểm soát chất lượng dữ liệu (Data Quality Gate) và bảo toàn các bản ghi lỗi phục vụ kiểm toán.
* **Đầu vào:** Hai tệp Parquet đại diện gồm `yellow_tripdata_2024-01.parquet` (2.964.624 dòng) và `yellow_tripdata_2025-01.parquet` (3.475.226 dòng).
* **Lý do lựa chọn phạm vi (Quyết định G7 - Mục I):**
  * Giai đoạn 2009–2014 bị loại trừ do chỉ lưu tọa độ GPS rời rạc (`Start_Lon/Lat`, `End_Lon/Lat`), chưa có mã vùng; việc chuyển đổi sang 265 Taxi Zones qua Point-in-Polygon rất tốn tài nguyên và dễ sai số biên.
  * Từ 2015 trở đi, TLC chuẩn hóa sang 265 Taxi Zones (`PULocationID`, `DOLocationID`). Việc chọn hai kỳ 2024-01 và 2025-01 cho phép kiểm tra tính tương thích schema đa năm (điển hình là phụ phí `cbd_congestion_fee` mới xuất hiện từ 2025) và phục vụ so sánh cùng kỳ (YoY).

---

### 2.2. Thiết kế Bảng Staging (`sql/02_staging/02_stg_yellow_trip.sql`)

Hệ thống thiết kế hai bảng chuyên biệt trong schema `stg`:
* **`stg.yellow_trip` (Dữ liệu hợp lệ):**
  * *Tối ưu kiểu dữ liệu:* Dùng `DECIMAL(10,2)` (5 bytes) thay vì `DECIMAL(18,2)` (9 bytes) cho 11 cột tiền tệ và cự ly, giúp **tiết kiệm 44 bytes/dòng (~280 MB bộ nhớ)** trên gần 6,5 triệu bản ghi.
  * *Thích ứng Schema (Schema Evolution):* Các phụ phí mới (`congestion_surcharge`, `airport_fee`, `cbd_congestion_fee`) được đặt `DEFAULT 0.0`, tự động bù giá trị khi nạp các năm cũ chưa có trường này.
  * *Khóa và chỉ mục:* Tạo khóa tự tăng `stg_trip_id BIGINT IDENTITY(1,1)` và non-clustered index trên `(batch_id)`, `(pickup_datetime)`.
* **`stg.yellow_trip_reject` (Lưu vết kiểm toán lỗi):** Giữ nguyên cấu trúc chuyến đi vi phạm, bổ sung cột `reject_reason VARCHAR(255)` lưu mã lỗi và `rejected_at DATETIME2`.
* **Cột truy vết (Data Lineage):** Cả hai bảng đều lưu `batch_id` (tham chiếu `meta.etl_batch`), `source_file` (tên tệp Parquet) và `source_row_number` (vị trí dòng gốc từ 0 đến $N-1$) để truy vết ngược nguồn.
* **Vì sao có bảng Reject:** Thay vì loại bỏ âm thầm (silent drop), bảng reject đảm bảo nguyên tắc bảo toàn dữ liệu, phục vụ kiểm toán đối soát: $\text{rows\_read} = \text{rows\_loaded} + \text{rows\_rejected}$.

---

### 2.3. Quy trình Xử lý ETL và Sơ đồ Luồng

Pipeline `load_yellow_trip` triển khai kỹ thuật **Streaming Chunking** tuần tự:

```mermaid
flowchart TD
    A["Tệp Parquet Nguồn (data/source/)"] --> B{"Kiểm tra Idempotency<br>is_period_loaded()"}
    B -- "Đã nạp" --> C["Bỏ qua (Skip)"]
    B -- "Chưa nạp" --> D["Khởi tạo Batch: start_batch()<br>Xóa dữ liệu cũ của source_file"]
    D --> E["Đọc theo khối (PyArrow chunk_size = 100,000)"]
    E --> F["Chuẩn hóa tên cột snake_case & bù cột thiếu 0.0"]
    F --> G["Kiểm tra Quy tắc Làm sạch G9"]
    G --> H{"Hợp lệ?"}
    H -- "PASS" --> I["Nạp stg.yellow_trip"]
    H -- "FAIL" --> J["Nạp stg.yellow_trip_reject (kèm reject_reason)"]
    I --> K{"Còn khối tiếp?"}
    J --> K
    K -- "Còn" --> E
    K -- "Hết" --> L["Ghi Metadata: end_batch()<br>mark_period_loaded(Success)"]
```

1. **Đọc theo khối (100.000 dòng):** Dùng `pyarrow.parquet.ParquetFile.iter_batches(batch_size=100_000)` giúp kiểm soát RAM luôn dưới 150 MB, tránh hoàn toàn lỗi tràn bộ nhớ.
2. **Chuẩn hóa & Làm sạch:** Đổi tên sang `snake_case`, ép kiểu số nguyên nullable (`Int16`, `Int32`), đánh giá quy tắc G9 bằng vector hóa pandas/numpy.
3. **Nạp phân luồng:** Nạp đồng thời dòng hợp lệ vào `stg.yellow_trip` và dòng lỗi vào `stg.yellow_trip_reject` qua cơ chế bulk insert `fast_executemany` ($\sim 25.000$ dòng/giây).
4. **Metadata & Idempotency:** Ghi nhận `rows_read, rows_loaded, rows_rejected` vào `meta.etl_batch`. Tự động bỏ qua tệp đã nạp thành công qua hàm `is_period_loaded()`.

---

### 2.4. Bảng Quy tắc Làm sạch Dữ liệu (Mục I.4 & Quyết định G9)

Các lỗi vi phạm được gắn mã độc lập; bản ghi phạm nhiều lỗi được nối bằng dấu `;`:

| Mã lỗi (`reject_reason`) | Điều kiện kiểm tra | Ý nghĩa nghiệp vụ | Bằng chứng từ Profiling (Mục I.4) |
|---|---|---|---|
| `DROPOFF_LE_PICKUP` | `dropoff <= pickup` | Giờ trả trước hoặc bằng giờ đón | Lỗi đồng hồ GPS hoặc tài xế hủy cuốc ngay khi vừa mở. |
| `DURATION_EXCEEDS_24H` | `(dropoff - pickup) > 24h` | Thời lượng chuyến đi phi thực tế | Taxi nội thành kéo dài nhiều ngày do quên tắt đồng hồ tính cước. |
| `DISTANCE_LE_ZERO` | `trip_distance <= 0` hoặc `NULL` | Cự ly di chuyển bằng 0 hoặc âm | Chiếm tỷ trọng lớn nhất do lỗi công-tơ-mét không đo được hành trình. |
| `NEGATIVE_FARE` | `fare_amount < 0` | Tiền cước âm | Xuất hiện ở các giao dịch hoàn tiền, tranh chấp hoặc điều chỉnh. |
| `INVALID_TOTAL_AMOUNT` | `total_amount < 0` hoặc `> 1000` | Tổng tiền âm hoặc vượt ngưỡng 1.000$ | Ngưỡng 1.000$ theo quyết định G9; vượt ngưỡng là do nhập sai. |
| `OUT_OF_PERIOD` | `pickup` ngoài tháng nạp | Lạc kỳ thu thập dữ liệu | File 2024-01 chứa các cuốc đón từ năm 2008, 2023. |
| `INVALID_DATETIME` | `pickup` hoặc `dropoff` bị `NULL` | Thiếu mốc thời gian | Không đủ khóa ngoại để ánh xạ vào `Dim_Date` và `Dim_Time`. |

*(Các trường hợp số khách lạ $0, >6$ hoặc cự ly $>100$ dặm không bị reject mà được giữ lại để gán Unknown/Invalid ở tầng DDS theo quyết định G3, G5).*

---

### 2.5. Số liệu Đã Kiểm chứng và Đánh giá Chất lượng Nguồn

#### 2.5.1. Số liệu thực tế sau khi nạp (từ `06_reject_statistics.sql`)
| Tháng | Số dòng đọc | Dòng nạp (hợp lệ) | Dòng bị loại | Tỷ lệ loại |
|:---:|:---:|:---:|:---:|:---:|
| **2024-01** | 2.964.624 | 2.869.967 | 94.657 | **3,19%** |
| **2025-01** | 3.475.226 | 3.253.069 | 222.157 | **6,39%** |
| **TỔNG** | **6.439.850** | **6.123.036** | **316.814** | **4,92%** |

#### 2.5.2. Nhận xét về chất lượng nguồn dữ liệu
* **Biến động tỷ lệ lỗi:** Tỷ lệ loại ở tháng `2025-01` (6,39%) cao gấp đôi `2024-01` (3,19%), chủ yếu do sự gia tăng đột biến của các chuyến có quãng đường bằng 0 (`DISTANCE_LE_ZERO`) và các giao dịch cước âm/hủy cuốc đầu năm 2025.
* **Hiện tượng ở nhóm Flex Fare (`payment_type = 0`):**
  * Nhóm thanh toán **Flex Fare (`payment_type = 0`)** có tỷ lệ bị reject cao vượt trội so với Thẻ (`payment_type = 1`) và Tiền mặt (`payment_type = 2`).
  * *Nguyên nhân:* Đây là các chuyến thỏa thuận giá ngoài hoặc chuyến bị khách hủy giữa chừng, thường xuyên đồng thời vi phạm: cự ly bằng 0 (`trip_distance = 0`), cước âm/bằng 0 (`fare_amount <= 0`) và tổng tiền bất thường.
  * *Hệ quả phân tích BI:* Phần lớn bản ghi Flex Fare bị giữ lại tại bảng Reject khiến số lượng chuyến của nhóm này ở tầng DDS và báo cáo Power BI suy giảm đáng kể. Các nhà phân tích cần lưu ý hiện tượng này để tránh kết luận sai lệch về thị phần thanh toán Flex Fare.

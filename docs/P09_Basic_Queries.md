# TÀI LIỆU TASK P09 – TRUY VẤN SQL YÊU CẦU CƠ BẢN (#1–5, #7–8)

* **Hạng mục:** `P09` – Truy vấn yêu cầu cơ bản (`#1–5`, `#7–8`; yêu cầu `#6` là Dashboard thuộc `P12`)
* **Người chủ trì:** Nguyễn Phú Hiệu | **Phối hợp:** Cường (`P07`/`P08` – chốt dữ liệu & KPI)
* **Hạn:** `01/01/2027`
* **Tệp SQL:** [sql/06_analysis/09_basic_requirements.sql](file:///d:/Hocki7/BI/dw-taxi/sql/06_analysis/09_basic_requirements.sql)
* **Trạng thái:** Đã viết xong toàn bộ 7 truy vấn (kèm kiểm tra phạm vi & đối soát doanh thu), tương thích cả 6 kỳ, 8 kỳ lẫn 24 tháng. **Chờ DB nạp xong dữ liệu để chạy lấy kết quả kiểm chứng thật.**

---

## 1. Tham số điều khiển

Đầu file [09_basic_requirements.sql](file:///d:/Hocki7/BI/dw-taxi/sql/06_analysis/09_basic_requirements.sql) có 3 tham số:

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `@period_from` | `NULL` | Kỳ bắt đầu dạng `'YYYY-MM'` (`NULL` = không giới hạn dưới) |
| `@period_to` | `NULL` | Kỳ kết thúc dạng `'YYYY-MM'` (`NULL` = không giới hạn trên) |
| `@top_n` | `10` | Số tuyến đường phổ biến nhất trả về ở truy vấn `#7` |

Tất cả phép cộng dòng đều dùng `COUNT_BIG` và tổng tiền ép `DECIMAL(18,2)` để không bị tràn số khi chạy trên dữ liệu 24 tháng.

---

## 2. Danh mục truy vấn và cách xử lý `Unknown` / `Invalid`

| Mã | Yêu cầu đề bài | Bảng / chiều sử dụng | Quy tắc xử lý đặc biệt |
|---|---|---|---|
| `0_coverage` | Kiểm tra phạm vi kỳ thực tế | `fact_trip`, `dim_date` | Hiển thị từng `period_key`, số chuyến, doanh thu, ngày nhỏ nhất/lớn nhất trước khi đọc `#1–#8`. |
| `#1a`, `#1b`, `#1c` | Trips & hành khách: **ngày → tháng → năm** | `fact_trip`, `dim_date`, `dim_passenger_group` | Theo **G5**: chỉ cộng `passenger_count BETWEEN 1 AND 6` vào `valid_passengers`. Giá trị `NULL / 0 / > 6` được tách thành `unknown_passenger_trips` và `unknown_passenger_pct`. |
| `#2a`, `#2b` | Doanh thu **borough × vendor** theo thời điểm | `fact_trip`, `dim_date`, `dim_time`, `dim_location` (PU), `dim_vendor` | Phân tích theo `year/month` (`#2a`) và khung giờ `time_band` (`#2b`), kèm `revenue_per_trip_usd`. Giữ đủ 5 quận + `EWR`, `Unknown`, `N/A`. |
| `#3` | **Payment type** theo **borough × tháng** | `fact_trip`, `dim_date`, `dim_location` (PU), `dim_payment_type` | Bao gồm mã `0–6` và `-1` (`Unknown`); tính thêm tỷ trọng chuyến `trip_share_pct_in_borough_month`. |
| `#4a`, `#4b`, `#4c` | **Pickup / Dropoff** theo giờ, ngày trong tuần, tháng | `fact_trip`, `dim_date` (2 vai trò), `dim_time` (2 vai trò) | Tách rõ `date_key`/`pickup_time_key` (đón) và `dropoff_date_key`/`dropoff_time_key` (trả). `#4c` dùng `FULL OUTER JOIN` để không làm rơi chuyến qua nửa đêm cuối tháng. |
| `#5` | **Passenger group × rate code × distance band** | `fact_trip`, `dim_passenger_group`, `dim_rate_code`, `dim_distance_band` | Giữ đủ `Unknown` (số khách) và `Invalid` (`distance <= 0 / NULL / > 100` theo **TC28**). `avg_valid_distance_miles` chỉ tính trên nhóm khác `Invalid`. |
| `#7a`, `#7b` | **Top-N tuyến đường phổ biến** (`PU → DO`) | `fact_trip`, `dim_location` (PU & DO) | `#7a` lấy toàn bộ zone; `#7b` loại bỏ `location_id IN (-1, 264, 265)` để xem các tuyến xác định rõ khu vực. |
| `#8` | **Tổng doanh thu** + đối soát | `fact_trip`, `stg.yellow_trip` | Tổng hợp `total_amount`, `revenue_per_trip_usd`, phân rã `fare`, `tip`, `tolls`, `mta_tax`, `total_surcharge` (5 khoản phí theo **MR3**) và so sánh trực tiếp với `stg.yellow_trip` (`PASS`/`FAIL`). |

---

## 3. Cách chạy và kiểm chứng

### Chạy trong Docker (khuyến nghị)
```powershell
docker exec mage-taxi python /home/src/scripts/run_sql_file.py /home/src/sql/06_analysis/09_basic_requirements.sql
```
*(Nếu muốn lưu toàn bộ kết quả ra file log để gửi cho Hảo/Cường đối soát dashboard `P12–P14`:)*
```powershell
docker exec mage-taxi python /home/src/scripts/run_sql_file.py /home/src/sql/06_analysis/09_basic_requirements.sql > docs/p09_output.log
```

### Chạy trong SSMS / VS Code
Mở [09_basic_requirements.sql](file:///d:/Hocki7/BI/dw-taxi/sql/06_analysis/09_basic_requirements.sql), kết nối vào `NYCTaxi_DW` (Docker: `localhost,1433`, user `sa`), chỉnh `@period_from` / `@period_to` / `@top_n` nếu cần rồi bấm **Execute (F5)**.

### Checklist nghiệm thu `P09`
- [ ] `0_coverage` hiển thị đúng đủ các kỳ nhóm đã chốt.
- [ ] `#8` trả `reconcile_status = PASS` (`total_revenue_usd = staging_revenue_usd`).
- [ ] Tổng `trips` ở `#1a`, `#1b`, `#2a`, `#3`, `#5` đều bằng `total_trips` ở `#8`.
- [ ] Không xuất hiện giá trị chia cho 0 hoặc tràn kiểu `INT`.
- [ ] Lưu output/ảnh chụp kết quả thật đưa vào báo cáo PDF (`P17`) và bàn giao đối soát cho Hảo (`P12`, `P13`) & Huy (`P10`).

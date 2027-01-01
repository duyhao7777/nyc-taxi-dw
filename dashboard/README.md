# Hướng dẫn Dashboard BI — NYC Yellow Taxi DW (P12, P13, P14)

Bộ sản phẩm BI đầy đủ cho giai đoạn 3 (phụ trách: **Hảo**), đồng bộ 100% công thức KPI với **SSAS `Model.bim` (P11)** và **SQL (`09_basic_requirements.sql` P09, `p10_extended_analysis.sql` P10)**.

Phạm vi dữ liệu thực tế trong Docker SQL Server `NYCTaxi_DW`: **24 tháng (`2024-01` → `2025-12`)**, **85.743.992 chuyến hợp lệ**, tổng doanh thu **`$2.472.955.364,07`**.

---

## 1. Cấu trúc tệp

| Tệp | Công dụng |
|---|---|
| `prepare_data.py` | Chuyển `data/source/taxi_zones/taxi_zones.shp` (EPSG:2263) → **GeoJSON** + **TopoJSON** + **centroids**, và xuất toàn bộ bảng tổng hợp SQL (read-only) + `reconcile_summary.json` vào `dashboard/data/`. |
| `update_pbi_model.ps1` | Cập nhật trực tiếp mô hình Tabular đang mở trong **Power BI Desktop** (`msmdsrv`) qua TOM: sửa 11 quan hệ (Pickup = Active, Dropoff = Inactive giống SSAS `Model.bim`), tạo **3 hierarchies**, thêm **32 DAX measures** (6 display folders), cấu hình `SortByColumn` và ẩn khóa kỹ thuật. |
| `nyc_taxi_theme.json` | Custom Theme Power BI (Navy `#0F172A` / Taxi Gold `#F5B700`). |
| `build_pbir_report.py` | Sinh **4 trang báo cáo PBIR v2.0.0** (`1920 × 1080`) gồm hơn 40 visual vào file `.pbix` (giữ nguyên `DataModel`). |
| `app.py`, `geo.py`, `logic.py` | **Interactive Web Dashboard (Streamlit + Plotly + PyDeck)** gồm bản đồ **Choropleth 263 vùng** (Pickup / Dropoff / Net) và **bản đồ 3D ArcLayer Top-N tuyến lộ trình (`PU → DO`)**. |
| `data/` | GeoJSON/TopoJSON 263 vùng + CSV tổng hợp đã đối soát SQL (`reconcile_summary.json`). |

---

## 2. Chạy Dashboard tương tác (Streamlit + PyDeck 3D Map)

```powershell
# (Tùy chọn) Cập nhật lại dữ liệu tổng hợp từ Docker SQL Server:
.\.venv\Scripts\python.exe dashboard\prepare_data.py

# Mở dashboard web tương tác:
.\.venv\Scripts\streamlit.exe run dashboard\app.py
```

4 tab đầy đủ:
1. **Tổng quan (P12):** Cơ bản `#1, #2, #3, #5, #6, #8` (KPI cards, Borough × Revenue/Trips, xu hướng Tháng/Ngày, Borough × Vendor, cơ cấu Payment Type, Hourly bar, Matrix Passenger × Distance).
2. **Bản đồ & Tuyến (P13):** Cơ bản `#7` & Mở rộng `#5a` (**Choropleth 263 vùng** tách Pickup / Dropoff / Chênh lệch + **3D ArcLayer Top-N tuyến** có thanh trượt chọn `N` + bảng đối chiếu `Known Zones` vs `All Zones`).
3. **Phân tích nâng cao (P14):** Mở rộng `#1, #2, #3, #4, #5b` (Heatmap Quận × Tháng, xu hướng giờ Pickup vs Dropoff, Tip% & Vận tốc theo biểu phí, so sánh tháng 4–6 & tháng 5 vs 6 năm 2024/2025, phân rã Revenue/Trip gồm `CBD fee` 2025, biểu đồ MoM%/YoY%).
4. **Chất lượng & Đối soát (DQ):** Bảng coverage 24 tháng, đối soát `fact_trip = stg.yellow_trip`, thống kê `Unknown Passenger` (G5), `Invalid Distance` (TC28), `CBD Congestion Fee` (TC23) và từ điển KPI.

---

## 3. Cập nhật `NYC_Taxi_Dashboard.pbix` (Power BI Desktop)

1. Mở `NYC_Taxi_Dashboard.pbix` (đã kết nối DirectQuery `NYCTaxi_DW`).
2. Mô hình Tabular đã được cập nhật bằng `dashboard/update_pbi_model.ps1`:
   - `pu_location_key` & `pickup_time_key` & `date_key` = **Active**; các khóa `dropoff_*` & `do_location_key` = **Inactive** (dùng `USERELATIONSHIP`).
   - 3 hierarchies: `Date Hierarchy`, `Location Hierarchy`, `Time Hierarchy`.
   - 32 DAX measures chia làm 6 thư mục (`01 Core KPIs` … `06 Data Quality (TC28)`).
3. Bấm **Ctrl+S** trong Power BI Desktop để lưu `DataModel` mới vào `NYC_Taxi_Dashboard.pbix`, sau đó **đóng Power BI Desktop**.
4. Sinh 4 trang báo cáo PBIR v2.0.0:
   ```powershell
   .\.venv\Scripts\python.exe dashboard\build_pbir_report.py --input NYC_Taxi_Dashboard.pbix --output NYC_Taxi_Dashboard.pbix
   ```
   *(Nên xuất ra `NYC_Taxi_Dashboard_Full.pbix` trước để kiểm tra mở thử, sau đó thay thế file chính.)*
5. Mở lại file `.pbix` trong Power BI Desktop để xem cả 4 trang.
   - **Bản đồ polygon trong Power BI:** Bật *File → Options and settings → Options → Preview features → Shape map visual*, thêm visual **Shape map**, chọn *Map type → Custom map* → nạp file `dashboard/data/nyc_taxi_zones.topojson`, kéo `location_id` vào **Location**.
   - **Cảnh báo nếu có:** Nếu Power BI báo kiểm tra lại `Visual` do phiên bản schema, giữ bản backup gốc và báo để tinh chỉnh trường tương ứng.

---

## 4. Lưu ý quan trọng khi trình bày báo cáo (P16 / P17)

- **Bản đồ không gian:** `LocationID = -1, 264 (Unknown), 265 (Outside of NYC)` không có polygon trong shapefile; luôn chú giải rõ khi tách riêng khỏi bản đồ và bảng Top-N tuyến xác định.
- **Số hành khách (G5):** `passenger_count` NULL/0/>6 (đa số thuộc nhóm `Flex Fare`, `payment_code = 0`) được tách thành nhóm `Unknown`, không cộng vào `Valid Passengers`.
- **Tip Rate % (Card):** Chỉ tính trên `payment_code = 1` (Credit card) và `fare_amount > 0`.
- **Avg Speed (mph):** Chỉ tính trên `0 < distance ≤ 100`, `duration ≥ 1 phút`, tốc độ `≤ 100 mph`.
- **Payment / Rate Code trùng tên:** Cả mã `-1` và `5` đều có `payment_name = 'Unknown'`; cả mã `-1` và `99` đều có `rate_code_name = 'Unknown'`.
- **TC28 & TC23:** Giữ lại `trip_distance ≤ 0 / NULL / > 100` vào nhóm `Invalid` (không reject); `cbd_congestion_fee` bằng `0` cho năm 2024 và mang giá trị thực từ `01/2025`.

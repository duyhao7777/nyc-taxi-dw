# P08 – Định nghĩa KPI

Tài liệu này thống nhất cách tính các KPI để SQL, SSAS và dashboard ra cùng kết quả. Dữ liệu gồm 24 kỳ, từ 01/2024 đến 12/2025, lấy từ bảng `dds.fact_trip`.

## 1. Công thức các KPI

| KPI | Công thức | Điều kiện |
| :--- | :--- | :--- |
| Số chuyến (trips) | `SUM(trip_count)` | Mọi chuyến trong kho |
| Doanh thu (revenue) | `SUM(total_amount)`, đơn vị USD | Mọi chuyến trong kho |
| Doanh thu mỗi chuyến | `SUM(total_amount) / SUM(trip_count)` | Mọi chuyến trong kho |
| Số khách (passenger) | `SUM(passenger_count)` | Chuyến ghi từ 1 đến 6 khách |
| Tỷ lệ Unknown | Số chuyến Unknown / tổng số chuyến | Mọi chuyến trong kho |
| Tỷ lệ tip (tip rate) | `SUM(tip_amount) / SUM(fare_amount)` | Trả bằng thẻ (`payment_code = 1`) và tiền cước lớn hơn 0 |
| Quãng đường trung bình | `SUM(trip_distance)` / số chuyến được tính | Quãng đường trên 0 đến 100 dặm |
| Tốc độ (speed) | `SUM(trip_distance) / (SUM(trip_duration) / 60)`, đơn vị dặm/giờ | Quãng đường trên 0 đến 100 dặm, thời gian từ 1 phút, tốc độ không quá 100 dặm/giờ |
| Tuyến (route) | Số chuyến theo cặp nơi đón và nơi trả | Bỏ chuyến có nơi đón hoặc nơi trả mang mã -1, 264, 265 |
| MoM | (Tháng này - tháng trước) / tháng trước | Để trống nếu không có tháng trước |
| YoY | (Kỳ này - cùng kỳ năm trước) / cùng kỳ năm trước | Để trống nếu không có năm trước |

Thời gian tính theo giờ đón khách. Nếu mẫu số bằng 0 thì để trống, không ghi 0.

## 2. Giải thích từng KPI

### 2.1. Số chuyến

Công thức tính: `SUM(trip_count)`

Điều kiện: tính mọi chuyến trong kho.

Là số chuyến taxi hợp lệ sau khi làm sạch, không phải toàn bộ số chuyến TLC công bố. Mỗi dòng trong kho là một chuyến và có `trip_count = 1`, nên đếm số dòng cũng ra cùng kết quả.

### 2.2. Doanh thu

Công thức tính: `SUM(total_amount)`, đơn vị USD

Doanh thu mỗi chuyến: `SUM(total_amount) / SUM(trip_count)`

Điều kiện: tính mọi chuyến trong kho.

Là tổng cột `total_amount`, gồm tiền cước, thuế, phí và tip trả qua thẻ. Vì vậy đây không phải là thu nhập của tài xế. Không tự cộng các khoản tiền lại, vì ở nhiều chuyến file gốc ghi tổng không bằng các khoản cộng lại.

Với doanh thu mỗi chuyến, khi gộp nhiều tháng vẫn lấy tổng doanh thu chia tổng số chuyến, không lấy trung bình của từng tháng.

### 2.3. Số khách và nhóm Unknown

Công thức tính số khách: `SUM(passenger_count)`, chỉ tính chuyến ghi từ 1 đến 6 khách

Công thức tính tỷ lệ Unknown: số chuyến Unknown / tổng số chuyến

Khách được chia thành 4 nhóm:

| Số khách ghi trong dữ liệu | Nhóm |
| :--- | :--- |
| 1 | `Single_passenger` |
| 2 đến 4 | `Small_group` |
| 5 đến 6 | `Large_group` |
| Để trống, bằng 0 hoặc trên 6 | `Unknown` |

Chuyến Unknown vẫn tính vào số chuyến và doanh thu, nhưng không cộng vào số khách. Nhóm không đoán số khách cho các chuyến này, nên số khách thật cao hơn con số tính được. Khi báo cáo số khách cần ghi kèm tỷ lệ Unknown.

Mẫu số của tỷ lệ Unknown là tổng số chuyến. Nếu tính số khách trung bình thì mẫu số chỉ gồm các chuyến có từ 1 đến 6 khách.

### 2.4. Tỷ lệ tip

Công thức tính: `SUM(tip_amount) / SUM(fare_amount)`

Điều kiện: trả bằng thẻ (`payment_code = 1`) và tiền cước lớn hơn 0.

Chỉ tính chuyến trả thẻ vì dữ liệu TLC không ghi tip tiền mặt. Nếu tính chung, tỷ lệ sẽ thấp hơn thực tế. Chuyến trả thẻ nhưng không tip vẫn được tính, với tip bằng 0.

Mẫu số là tổng tiền cước của chính các chuyến đó. Không dùng `total_amount` làm mẫu số vì cột này đã gồm cả tip và các khoản phí.

Ví dụ cả 24 kỳ: 265.719.517,42 USD tip / 1.214.311.460,36 USD tiền cước = 21,88%.

### 2.5. Tốc độ và quãng đường trung bình

Công thức tính tốc độ: `SUM(trip_distance) / (SUM(trip_duration) / 60)`, đơn vị dặm/giờ

Điều kiện: quãng đường trên 0 đến 100 dặm, thời gian từ 1 phút và tốc độ không quá 100 dặm/giờ.

Công thức tính quãng đường trung bình: `SUM(trip_distance)` / số chuyến có quãng đường trên 0 đến 100 dặm

Tốc độ lấy tổng quãng đường chia tổng số giờ đi, không lấy trung bình tốc độ của từng chuyến. Mẫu số là tổng `trip_duration` chia 60 để đổi từ phút sang giờ. Kết quả tính cả lúc xe dừng hoặc kẹt đường.

Ví dụ cả 24 kỳ: 289.956.527,87 dặm / (1.477.193.890 phút / 60) = 11,78 dặm/giờ.

### 2.6. Tuyến

Công thức tính: `SUM(trip_count)` theo từng cặp nơi đón và nơi trả

Điều kiện: bỏ chuyến có nơi đón hoặc nơi trả mang mã -1, 264, 265.

Mỗi tuyến là một cặp nơi đón và nơi trả, có phân biệt chiều: từ A đến B khác từ B đến A. Chuyến đón và trả trong cùng khu vực cũng là một tuyến. Tuyến được xếp theo số chuyến, nếu bằng nhau thì xếp theo doanh thu.

Ba mã bị bỏ vì không chỉ một địa điểm cụ thể: -1 là không tra được, 264 là không rõ, 265 là ngoài New York.

Tuyến đông nhất trong 24 kỳ là từ Upper East Side South đến Upper East Side North, có 568.513 chuyến.

### 2.7. MoM và YoY

Công thức tính MoM: (tháng này - tháng trước) / tháng trước

Công thức tính YoY: (kỳ này - cùng kỳ năm trước) / cùng kỳ năm trước

Điều kiện: để trống nếu không có kỳ để so sánh.

MoM so với tháng liền trước, YoY so với cùng kỳ năm trước. Cả hai áp dụng cho số chuyến và doanh thu, mẫu số là giá trị của kỳ được so sánh. Tháng 01/2024 không có MoM và cả năm 2024 không có YoY vì không có dữ liệu năm 2023.

Ví dụ tháng 12/2025:

- MoM số chuyến: (4.198.040 - 3.723.770) / 3.723.770 = 12,74%
- YoY doanh thu: (132.906.029,04 - 105.812.370,14) / 105.812.370,14 = 25,61%

Khi nhận xét tăng giảm cần xem thêm tỷ lệ reject. Tỷ lệ này là 1,82% ở năm 2024 nhưng lên 6,98% ở năm 2025, nên có thể ảnh hưởng đến kết quả so sánh.

## 3. Cách xử lý dữ liệu đặc biệt

| Trường hợp | Số chuyến, doanh thu | Tốc độ | Quãng đường trung bình |
| :--- | :--- | :--- | :--- |
| Reject và duplicate | Không tính | Không tính | Không tính |
| Distance Invalid | Có tính | Không tính | Không tính |
| Duration = 0 | Có tính | Không tính | Có tính |

### 3.1. Reject

Dòng bị reject được lưu riêng ở `stg.yellow_trip_reject`, không vào kho nên không nằm trong KPI nào. Một dòng bị reject khi vi phạm ít nhất một trong các quy tắc:

- Thiếu hoặc sai giờ đón, giờ trả.
- Giờ trả trùng hoặc trước giờ đón.
- Chuyến dài hơn 24 giờ.
- Giờ đón không thuộc tháng của file.
- Tiền cước âm.
- Tổng tiền âm hoặc trên 1.000 USD.
- Trùng hoàn toàn với một dòng khác.

Tỷ lệ reject = số dòng bị reject / số dòng trong file gốc, không chia cho số chuyến trong kho.

### 3.2. Duplicate

Hai dòng là trùng khi giống hệt nhau ở cả 20 cột nghiệp vụ. Dòng đầu được giữ, các dòng lặp lại bị reject với mã `DUPLICATE_ROW`. Việc này làm trước khi vào kho, nên khi tính KPI không cần khử trùng nữa.

### 3.3. Distance Invalid

Là chuyến có quãng đường để trống, từ 0 trở xuống hoặc trên 100 dặm. Cả 24 kỳ có 1.852.642 chuyến như vậy (2,16%). Các chuyến này vẫn được giữ vì có doanh thu, chỉ bỏ ra khi tính tốc độ và quãng đường trung bình.

### 3.4. Duration = 0

Cột `trip_duration` đếm theo phút trên đồng hồ, không đếm theo giây. Chuyến đón lúc 10:00:05 và trả lúc 10:00:50 nằm trong cùng một phút nên được ghi là 0 phút. Cả 24 kỳ có 616.925 chuyến như vậy (0,72%).

Các chuyến này vẫn tính vào số chuyến và doanh thu, nhưng bỏ ra khi tính tốc độ để không chia cho 0.

## 4. Kết quả để đối chiếu

| KPI | Năm 2024 | Năm 2025 | Cả hai năm |
| :--- | ---: | ---: | ---: |
| Số chuyến | 40.421.702 | 45.322.290 | 85.743.992 |
| Doanh thu (USD) | 1.161.339.171,38 | 1.311.616.192,69 | 2.472.955.364,07 |
| Doanh thu mỗi chuyến (USD) | 28,73 | 28,94 | 28,84 |
| Số khách | 48.598.252 | 46.268.271 | 94.866.523 |
| Tỷ lệ Unknown | 10,79% | 21,67% | 16,54% |
| Tỷ lệ tip | 21,94% | 21,83% | 21,88% |
| Quãng đường trung bình (dặm) | 3,42 | 3,49 | 3,46 |
| Tốc độ (dặm/giờ) | 11,65 | 11,89 | 11,78 |

Số chuyến, doanh thu và số chuyến Unknown đã khớp với [báo cáo kiểm tra 24 kỳ](BaoCao_KiemTra_24_Ky.md). Số khách, tỷ lệ tip, quãng đường trung bình và tốc độ tính từ số liệu của dashboard, chưa chạy lại trên SQL và SSAS.

## 5. File liên quan

| Phần | File |
| :--- | :--- |
| SQL yêu cầu cơ bản (P09) | `sql/06_analysis/09_basic_requirements.sql` |
| SQL phân tích mở rộng (P10) | `sql/06_analysis/p10_extended_analysis.sql` |
| SSAS | `ssas/NYCTaxi_SSAS/Model.bim` |
| Power BI | `dashboard/update_pbi_model.ps1` |
| Dashboard web | `dashboard/prepare_data.py`, `dashboard/logic.py` |

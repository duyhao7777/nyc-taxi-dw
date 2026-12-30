# Hướng dẫn chạy nhanh mô hình SSAS (`NYCTaxi_SSAS`)

## 1. Mục đích

Toàn bộ mô hình Tabular `NYCTaxi_SSAS` đã được hoàn thiện sẵn trên nhánh `huy` (đầy đủ 9 bảng, quan hệ Star Schema, hierarchy và các measure DAX trong `Model.bim`). Bạn chỉ cần đổi nguồn kết nối sang database `NYCTaxi_DW` trên máy mình và bấm **Process** là có thể phân tích ngay trên Excel, không cần tạo lại bảng, quan hệ hay công thức.

## 2. Cần có sẵn

- **Hệ điều hành:** Windows 10/11 64-bit.
- **Công cụ:** Visual Studio 2022 hoặc 2026 đã cài extension **Microsoft Analysis Services Projects** (hỗ trợ `compatibilityLevel: 1600`) và **Microsoft Excel** (để mở *Analyze in Excel*).
- **Dữ liệu nguồn:** SQL Server đang chạy và đã có sẵn database `NYCTaxi_DW` (schema `dds`).
- **Lưu ý RAM:** Integrated Workspace nạp toàn bộ bảng vào bộ nhớ trong (In-Memory); nếu nạp thẳng dữ liệu 2 năm (~24 tháng), nên có **≥ 16 GB RAM** (khuyến nghị đóng bớt ứng dụng nặng trước khi Process).

## 3. 4 bước cắm dữ liệu và chạy

1. **Pull & mở project:**
   ```powershell
   git fetch origin
   git checkout huy
   git pull origin huy
   ```
   Mở file `ssas/NYCTaxi_SSAS/NYCTaxi_SSAS.slnx` bằng Visual Studio (có thể mở trực tiếp `NYCTaxi_SSAS.smproj` nếu VS 2022 chưa nhận định dạng `.slnx`) → mở `Model.bim`. Nếu Visual Studio hỏi chọn workspace, chọn **Integrated Workspace**.

2. **Đổi kết nối sang DB trên máy bạn (bắt buộc):**
   - Mở **Tabular Model Explorer** → **Data Sources** → chuột phải vào data source hiện có `SQL/127 0 0 1,1434;NYCTaxi_DW` → chọn **Change Source**.
   - Đổi `Server` sang máy chủ SQL Server của bạn (ví dụ `<server>,<port>` hoặc `localhost\SQLEXPRESS`), giữ nguyên `Database` là `NYCTaxi_DW`.
   - Chuột phải lại vào data source đó → chọn **Edit Permissions** (nếu được hỏi đăng nhập) để nhập lại tài khoản/mật khẩu SQL hoặc chuyển sang Windows Authentication (vì `Model.bim` không lưu mật khẩu). Nếu kết nối tới SQL Server trong Docker báo lỗi SSL, tắt **Encrypt Connection** hoặc bật **Trust Server Certificate**.
   - **Quan trọng:** Luôn sửa trực tiếp data source hiện có — *không* xóa hay tạo data source mới để tránh đứt liên kết của 9 bảng trong mô hình.

3. **Nạp dữ liệu vào mô hình:**
   - Trên thanh menu Visual Studio, chọn **`Extensions → Model → Process → Process All`**.
   - Chờ cả 9 bảng báo trạng thái **Success**, sau đó bấm **Close**.

4. **Chạy xem số liệu trên Excel:**
   - Bấm biểu tượng **Excel (Analyze in Excel)** trên thanh công cụ Visual Studio (nếu Excel hiện thanh cảnh báo bảo mật, bấm **Enable**).
   - Kéo thẳng các hierarchy và measure đã dựng sẵn vào PivotTable để xem và đối chiếu số liệu.

## 4. 3 lưu ý nhanh

- **Ô `MoM %` / `YoY %` trống trong Visual Studio:** 4 measure tăng trưởng theo kỳ hiện trống ở *Measure Grid* là hoàn toàn bình thường (do chưa có ngữ cảnh thời gian); khi mở Excel và kéo `Date Hierarchy` vào **Rows**, toàn bộ số liệu sẽ tự hiển thị.
- **Không commit cấu hình local:** Nếu chỉ chạy xem cục bộ, tuyệt đối không commit mật khẩu hay thay đổi chuỗi kết nối cá nhân trong `Model.bim`; sau khi dùng xong hãy chạy `git restore ssas/NYCTaxi_SSAS/Model.bim` để giữ repo sạch.
- **Xử lý nhanh khi lỗi Docker hoặc thiếu RAM:** Nếu kết nối Docker timeout, kiểm tra lại container SQL Server đã bật và dùng dạng `127.0.0.1,<port>` thay cho `localhost,<port>`; nếu máy thiếu RAM khi Process 2 năm, hãy tắt các ứng dụng nặng hoặc triển khai sang instance SSAS độc lập thay vì Integrated Workspace.

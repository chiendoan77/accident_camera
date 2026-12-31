# Quy trình phát hiện và duyệt clip

## Chọn nguồn

Chạy từ thư mục gốc. Không truyền đối số để quét cả hai thư mục `cctv` và `dash` trong `paths.input`. Có thể chọn nhiều video theo tên hoặc đường dẫn, kể cả đường dẫn có khoảng trắng.

```powershell
py main.py
py main.py 5.mp4 1.mp4 --out ket_qua_thu
py main.py 4.mp4 --cam cctv --roi roi/4.json --out ket_qua_roi
py main.py "D:\Camera giao thông\hanhtrinh.mp4" --cam dash
py main.py "D:\Camera01" --cam cctv
```

Loại camera lấy từ tên thư mục chứa video. Nguồn ngoài hai thư mục đã đặt tên dùng `detect.default_camera`. Tham số `--cam` áp dụng cho cả lượt. Khi chọn một thư mục riêng, chương trình chỉ lấy video trực tiếp trong đó. Dùng `--model` để chọn trọng số khác.

Mỗi vùng quan tâm (ROI) là một danh sách JSON gồm các đỉnh [x, y] theo pixel ảnh gốc. Chỉ dùng `--roi` cho CCTV có cùng góc quay và kích thước. Bỏ tùy chọn này để xét toàn khung.

## Duyệt kết quả

1. Xem kết luận và các giây báo trong `ket_qua/tong_hop.csv`. Một video lỗi sẽ có dòng báo lỗi và lượt chạy tiếp tục.
2. Mở PNG và CSV trong thư mục theo tên video, ví dụ `ket_qua/4/`. Xem các clip `xac_nhan` trước, sau đó đến `nghi_ngo`. Điền `dung` hoặc `sai` vào cột `duyet` trên dòng có tên clip trong CSV. Danh sách clip hiện hành lấy theo CSV.
3. Điền giây tai nạn đã xác minh trong cột `giay_tai_nan` của `ket_qua/moc_kiem_tra.csv`. Phân cách nhiều mốc bằng dấu chấm phẩy. Ghi `-` khi đã xác nhận không có tai nạn, để trống khi chưa biết.
4. Chạy `py main.py --evaluate`. Nếu đã chọn `--out` thì dùng lại cùng thư mục.

**Chạy lại cùng đích sẽ ghi đè bảng tổng hợp, CSV và biểu đồ của video được xử lý.** Dùng `--out` riêng khi chạy thử.

## Kiểm tra theo loại camera

Chạy `py main.py --cam cctv` hoặc `py main.py --cam dash` để phát hiện riêng từng nhóm. Dùng `py main.py --evaluate --cam cctv` hoặc `py main.py --evaluate --cam dash` để đọc lại kết quả đã duyệt mà không chạy mô hình. Khi dùng thư mục đích riêng, truyền cùng `--out` cho cả hai bước.

Kết quả đánh giá cho biết số video đã xử lý, số video có mốc xác minh và những mốc bị bỏ sót. Chỉ điền mốc đã kiểm chứng để tránh tính nhầm cảnh chưa rõ.

## Đọc CSV và biểu đồ

Mỗi dòng CSV ứng với một khung lấy mẫu. `frame` đếm từ 0 trên video gốc, `time_s` là thời điểm lấy mẫu. `accident_conf` là điểm cao nhất của hộp Accident qua ngưỡng và ROI. Số 0 biểu thị mẫu không có hộp hợp lệ. `canh_bao` đánh dấu thời điểm báo. Các cột từ `clip` tới `duyet` chỉ có giá trị ở mẫu đầu tiên trong đoạn cắt.

- Hai đường dùng chung trục thời gian tính bằng giây ở phía trên. Đường xanh phía trên nối điểm Accident của từng mẫu. Đường đứt là ngưỡng đỉnh. Tam giác xanh đánh dấu xác nhận, tam giác vàng đánh dấu nghi ngờ.
- Với CCTV, đường dưới biểu diễn số vùng Accident được theo dõi ở từng mẫu. `track_ids` là các ID của vùng ghép theo IoU, không định danh từng xe.
- Với dashcam, đường dưới biểu diễn `flow_pct_s` theo phần trăm chiều rộng ảnh mỗi giây. Đường ngắt ở mẫu thiếu dữ liệu, chẳng hạn lúc đổi cảnh. Đây là chuyển động trên ảnh, không quy đổi ra vận tốc xe.

## Gửi kết quả khi cần

Xử lý mặc định chỉ lưu trên máy. Dùng `py main.py --drive-login` để đăng nhập Google Drive. Lệnh `py main.py --upload-only 4` gửi CSV duyệt của thư mục 4 cùng các clip đánh dấu `dung`. Bỏ tên thư mục để xét toàn bộ kết quả. Thư mục chưa có clip được duyệt đúng sẽ được bỏ qua.

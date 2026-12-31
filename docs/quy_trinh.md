# Quy trình phát hiện và duyệt clip

## Chọn nguồn

Chạy từ thư mục gốc. Không truyền đối số để quét cả hai thư mục `cctv` và `dash` trong `paths.input`. Có thể chọn nhiều video theo tên hoặc đường dẫn, kể cả đường dẫn có khoảng trắng.

```powershell
py main.py
py main.py 5.mp4 1.mp4 --out ket_qua_thu
py main.py 5.mp4 --conf 0.60 --out ket_qua_thu_60
py main.py 4.mp4 --cam cctv --roi roi/4.json --out ket_qua_roi
py main.py "D:\Camera giao thông\hanhtrinh.mp4" --cam dash
py main.py "D:\Camera01" --cam cctv
```

Loại camera lấy từ tên thư mục chứa video. Nguồn ngoài hai thư mục đã đặt tên dùng `detect.default_camera`. Tham số `--cam` áp dụng cho cả lượt. Khi chọn một thư mục riêng, chương trình chỉ lấy video trực tiếp trong đó. Dùng `--model` để chọn trọng số khác.

Mỗi vùng quan tâm (ROI) là một danh sách JSON gồm các đỉnh [x, y] theo pixel ảnh gốc. Chỉ dùng `--roi` cho CCTV có cùng góc quay và kích thước. Bỏ tùy chọn này để xét toàn khung.

## Điều chỉnh ngưỡng

Cả CCTV và dashcam mặc định cần 3 mẫu liên tiếp có điểm Accident từ 50% trong cửa sổ 2 giây. Chỉnh `detect.confidence`, `detect.min_consecutive`, `detect.window_s` và `detect.fps_divisor` trong cấu hình. Dùng `--conf 0.60` hoặc `--conf 60%` để thử riêng một lượt. Với video 30 FPS và số chia 10, chương trình lấy 3 mẫu/giây.

## Kết quả của mỗi video

Trong thư mục riêng của từng nguồn, mỗi lần báo có một cặp MP4 cùng số thứ tự. Ví dụ với lần báo đầu của `5.mp4`:

- `5_mp4_001_tong_hop.mp4` dài tối đa 9 giây, gồm 4 giây trước, 2 giây cảnh báo và 3 giây sau.
- `5_mp4_001_accident_2s.mp4` chỉ chứa cửa sổ cảnh báo.

Tất cả các lần báo của nguồn dùng chung một biểu đồ và hai CSV. Với CCTV, bảng chuyển động có đuôi `_tracking.csv`. Với dashcam, bảng này có đuôi `_flow.csv`. Khi không có cảnh báo, chỉ xuất PNG và hai CSV.

## Duyệt kết quả

1. Xem kết luận và các giây báo trong `ket_qua/tong_hop.csv`. Một video lỗi sẽ có dòng báo lỗi và lượt chạy tiếp tục.
2. Mở PNG và CSV chính trong thư mục theo tên video, ví dụ `ket_qua/5/5_mp4.csv`. Xem từng cặp video và điền `dung` hoặc `sai` vào cột `duyet` trên dòng có tên clip. Danh sách clip hiện hành lấy theo CSV.
3. Điền giây tai nạn đã xác minh trong cột `giay_tai_nan` của `ket_qua/moc_kiem_tra.csv`. Phân cách nhiều mốc bằng dấu chấm phẩy. Ghi `-` khi đã xác nhận không có tai nạn, để trống khi chưa biết.
4. Chạy `py main.py --evaluate`. Nếu đã chọn `--out` thì dùng lại cùng thư mục.

**Chạy lại cùng đích sẽ ghi đè bảng tổng hợp, CSV và biểu đồ của video được xử lý.** Dùng `--out` riêng khi chạy thử.

## Kiểm tra theo loại camera

Chạy `py main.py --cam cctv` hoặc `py main.py --cam dash` để phát hiện riêng từng nhóm. Dùng `py main.py --evaluate --cam cctv` hoặc `py main.py --evaluate --cam dash` để đọc lại kết quả đã duyệt mà không chạy mô hình. Khi dùng thư mục đích riêng, truyền cùng `--out` cho cả hai bước.

Kết quả đánh giá cho biết số video đã xử lý, số video có mốc xác minh và những mốc bị bỏ sót. Chỉ điền mốc đã kiểm chứng để tránh tính nhầm cảnh chưa rõ.

## Đọc CSV và biểu đồ

Hai CSV có cùng cột `frame` và `time_s` để đối chiếu theo khung gốc và thời điểm lấy mẫu. Trong CSV chính, `accident_conf` là điểm cao nhất của hộp Accident qua ngưỡng hiển thị và ROI. Số 0 biểu thị mẫu không có hộp hợp lệ.

Mỗi dòng có `canh_bao` ghi tên và mốc cắt của cả hai video. Cột `clip` là video tổng hợp, `clip_cua_so` là video ngắn. Cột `ghi_chu` cho biết phần thiếu nếu nguồn quá ngắn. Trong CSV chuyển động, lọc `truoc_canh_bao` theo số thứ tự để xem 4 giây trước cửa sổ. Ví dụ, giá trị `1; 2` cho biết khung này nằm trong khoảng trước của cả hai lần báo.

- Các cột `mau_moi_giay`, `nguong_conf` và `so_mau_lien_tiep` cho biết tốc độ lấy mẫu, ngưỡng áp dụng và số mẫu liên tiếp đạt ngưỡng trong cửa sổ. `accident_2s` bằng 1 khi đủ chuỗi, bằng 0 khi chưa đủ. `canh_bao` chỉ đánh dấu lần đầu đạt điều kiện của mỗi chuỗi.
- Hai đường dùng chung trục thời gian tính bằng giây ở phía trên. Đường xanh phía trên nối điểm Accident của từng mẫu. Đường đứt là ngưỡng confidence. Tam giác xanh đánh dấu thời điểm đủ chuỗi.
- Với CCTV, đường dưới biểu diễn số vùng Accident được theo dõi ở từng mẫu. `track_ids` là các ID của vùng ghép theo IoU, không định danh từng xe.
- Với dashcam, đường dưới biểu diễn `flow_pct_s` theo phần trăm chiều rộng ảnh mỗi giây. Đường ngắt ở mẫu thiếu dữ liệu, chẳng hạn lúc đổi cảnh. Đây là chuyển động trên ảnh, không quy đổi ra vận tốc xe.

## Gửi kết quả khi cần

Xử lý mặc định chỉ lưu trên máy. Dùng `py main.py --drive-login` để đăng nhập Google Drive. Lệnh `py main.py --upload-only 4` gửi CSV duyệt của thư mục 4 cùng các video tổng hợp đánh dấu `dung`. Bỏ tên thư mục để xét toàn bộ kết quả. Thư mục chưa có clip được duyệt đúng sẽ được bỏ qua.

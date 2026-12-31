# Thuật toán phát hiện tai nạn

## Lấy mẫu và phát hiện

Lấy mẫu theo thời gian với tốc độ tối đa 10 mẫu/giây. Nếu dấu thời gian không hợp lệ, ước tính từ số khung và FPS. So tương quan histogram H–S của hai mẫu liên tiếp. Khi tương quan dưới 0,40, bắt đầu theo dõi lại để tránh nối hai cảnh khác nhau.

YOLO nhận ảnh gốc theo lô và chỉ giữ hộp thuộc lớp Accident có độ tin cậy từ 0,30. Nếu có ROI, trung điểm cạnh dưới hộp phải nằm trong hoặc trên biên đa giác.

## Ghép hộp và xét sự kiện

Mỗi hộp được ghép với vệt theo dõi còn trống có IoU lớn nhất nếu đủ ngưỡng. Mỗi vệt chỉ nhận một hộp trong mỗi mẫu. Bảng dưới ghi các giá trị mặc định theo loại camera.

| Camera | Cửa sổ xác nhận | IoU tối thiểu | Đỉnh tối thiểu | Thời gian giữ vệt đã báo sau lần thấy cuối |
|---|---:|---:|---:|---:|
| CCTV | 2 giây | 0,30 | 0,60 | 60 giây |
| Dash | 1 giây | 0,15 | 0,78 | 10 giây |

- **Xác nhận** khi vệt đã đủ thời gian, có ít nhất 3 lần thấy hộp và chiếm ít nhất một nửa số mẫu trong cửa sổ. Trung bình độ tin cậy của các lần thấy hộp phải đạt 0,38 và đỉnh phải đủ ngưỡng camera.
- **Nghi ngờ** khi có ít nhất 4 lần thấy hộp trong 0,70 giây, trung bình đạt 0,40 và đỉnh đủ ngưỡng. Với video dưới 6 FPS, dùng 3 lần trong 1 giây.

Một vệt đang nghi ngờ có thể chuyển thành xác nhận và cập nhật giây báo. Các lần thấy tiếp theo trên cùng vệt cập nhật độ tin cậy cao nhất.

## Cắt và đánh giá

Cắt từ 5 giây trước lần thấy đầu tiên đến 8 giây sau lúc báo, giới hạn trong thời lượng nguồn. Gộp các đoạn chạm hoặc giao nhau, ưu tiên mức xác nhận. Một clip có thể chứa nhiều lần báo. Độ dài thay đổi theo diễn biến.

Tính riêng từng loại camera. Tỷ lệ bao phủ là phần mốc đã kiểm chứng nằm trong clip. Độ trễ bằng giây báo gần nhất trong clip trừ giây tai nạn. Báo giả mỗi giờ lấy số clip đánh dấu sai chia tổng thời lượng nguồn đã duyệt đủ tính theo giờ. Mốc tham khảo được loại khỏi phép tính.

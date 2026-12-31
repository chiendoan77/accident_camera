# Phát hiện Accident trong cửa sổ trượt 2 giây

## Lấy mẫu theo FPS của video

Chia FPS nguồn cho `detect.fps_divisor` rồi lấy phần nguyên. Mặc định số chia là 10. Lấy mẫu đều theo thời gian, ít nhất một mẫu mỗi giây khi nguồn cho phép. Nếu FPS không hợp lệ, dùng `detect.fallback_fps`.

| FPS nguồn | Mẫu mỗi giây | Mẫu trong 2 giây |
|---:|---:|---:|
| 60 | 6 | 12 |
| 30 | 3 | 6 |
| 29,97 | 2 | 4 |
| 25 | 2 | 4 |
| 15 | 1 | 2 |

Với nguồn dưới 20 FPS, mặc định chỉ lấy được tối đa 2 mẫu trong 2 giây. Khi đó không đủ 3 mẫu liên tiếp để báo. Có thể giảm số chia để lấy mẫu dày hơn.

## Điều kiện chuyển bước

YOLO chỉ trả về lớp `Accident`. Nếu có ROI, giữ hộp có trung điểm cạnh dưới nằm trong hoặc trên biên vùng. Mỗi mẫu lấy điểm cao nhất trong các hộp hợp lệ. Nhiều hộp trong cùng khung vẫn chỉ tính một mẫu.

Cửa sổ `accident_2s` trượt theo từng mẫu. Tại thời điểm t, chỉ xét các mẫu sau t − 2 giây đến hết t. Mỗi mẫu có điểm **từ 0,50 trở lên** nối dài chuỗi. Mẫu thiếu hộp, dưới ngưỡng hoặc bị gián đoạn khi lấy mẫu sẽ ngắt chuỗi.

- Đủ 3 mẫu liên tiếp thì báo ngay ở mẫu thứ ba và chuyển sang cắt clip.
- Chỉ báo một lần trong cùng chuỗi. Mẫu đạt tiếp theo kéo dài đoạn cần giữ. Khi chuỗi bị ngắt, lần báo mới cần đủ 3 mẫu liên tiếp lần nữa.
- Cả CCTV và dashcam dùng chung quy tắc. Điểm No Accident, chuyển động và ID theo dõi không tham gia quyết định.

Ví dụ, 55%, 50%, 64% tạo một cảnh báo. Chuỗi 80%, 49%, 90%, 88% chưa đủ vì mẫu 49% đã ngắt chuỗi.

## Biểu đồ và cắt clip

Với CCTV, ghép hộp theo IoU để hiển thị ID. Với dashcam, dùng optical flow để hiển thị chuyển động dư. Tương quan histogram H–S giúp tách cảnh cho hai tín hiệu này. `display_confidence` giữ lại điểm thấp để xem biểu đồ. Nếu ngưỡng báo thấp hơn mức hiển thị thì dùng ngưỡng báo khi gọi YOLO.

Mỗi lần báo tạo hai video từ cùng nguồn, kể cả khi các cảnh báo nằm gần nhau. Cửa sổ 2 giây kết thúc ngay sau khung kích hoạt cảnh báo để giữ khung này trong clip. Nếu chưa đủ 2 giây từ đầu nguồn, lấy 2 giây đầu hoặc toàn bộ phần hiện có nếu nguồn ngắn hơn.

Video ngắn chứa đúng cửa sổ trên. Video tổng hợp lấy thêm 4 giây trước cửa sổ và 3 giây sau cửa sổ. Khi đủ nguồn, đoạn từ giây 4 đến giây 6 của video tổng hợp trùng với video ngắn. Nếu thiếu thời lượng ở đầu hoặc cuối thì cắt phần hiện có, ghi chú trong CSV và giữ nguyên tốc độ. Ranh giới thực tế phụ thuộc vào thời điểm từng khung hình của nguồn.

Thời lượng do `detect.pre_s`, `detect.window_s` và `detect.post_s` quy định. Các mẫu chuyển động thuộc khoảng trước cửa sổ mang số thứ tự của cảnh báo tương ứng. Khi các khoảng chồng nhau, một mẫu có thể thuộc nhiều cảnh báo.

Tính riêng từng loại camera. Tỷ lệ bao phủ là phần mốc đã kiểm chứng nằm trong clip. Độ trễ bằng giây báo gần nhất trong clip trừ giây tai nạn. Báo giả mỗi giờ lấy số clip đánh dấu sai chia tổng thời lượng nguồn đã duyệt đủ tính theo giờ. Mốc tham khảo được loại khỏi phép tính.

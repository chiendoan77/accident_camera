# Tinh chỉnh phát hiện tai nạn với best.pt

[Quy trình](quy_trinh.md) · [Thuật toán](thuat_toan.md)

## Kiểm tra xuất từng cặp 9 giây và 2 giây trên 44 video

Đã xét 7.775 mẫu của 35 video CCTV và 9 video dashcam. Có 27 video phát cảnh báo, tạo 120 cặp CCTV và 40 cặp dashcam. Mỗi lần báo có một cặp riêng, kể cả khi hai đoạn tổng hợp chồng nhau. Số cặp không đại diện cho số vụ tai nạn thực tế. Chưa có mốc tai nạn đã kiểm chứng.

Đã kiểm tra thời lượng 320 MP4 theo CSV, cho phép sai lệch tối đa một khung hình và làm tròn mốc đến mili giây. Có 14 bản tổng hợp thiếu thời lượng nguồn. Biểu đồ của 5 nguồn chạy thử trước đó giữ nguyên. Hai lần báo ở 1.mp4 tạo hai cặp riêng, cùng dùng một PNG và hai CSV.

## Kiểm tra quy tắc accident_2s trên 5 video trước khi tách cặp

Chạy trực tiếp với `best.pt`, lấy phần nguyên của FPS chia 10. Yêu cầu 3 mẫu liên tiếp đạt ít nhất 50% trong 2 giây. Cả hai loại camera dùng cùng ngưỡng. Các phần bên dưới ghi lại lịch sử thử thuật toán trước đây.

| Video | Mẫu/giây | Số mẫu đạt ngưỡng | Lần báo (giây) | Số clip |
|---|---:|---:|---|---:|
| 5.mp4 | 3 | 9 | 10,667 | 1 |
| 1.mp4 | 3 | 24 | 23,000 và 24,667 | 1 |
| 3.mp4 | 2 | 0 | Không báo | 0 |
| 7.mp4 | 3 | 0 | Không báo | 0 |
| 8.mp4 | 3 | 8 | Không báo | 0 |

Ở 8.mp4, chuỗi dài nhất chỉ có 2 mẫu đạt ngưỡng. Ở 1.mp4, clip tạo ra nằm về cuối video và bỏ qua mốc tham khảo 8,2 giây. Cần đối chiếu thêm trước khi kết luận về độ chính xác.

## 31/12/2026 · Kiểm tra các trường hợp có dấu hiệu bỏ sót

Đã xét 44 video, gồm 35 CCTV và 9 dashcam. Có 7 video không có clip. Trong số này, 3 video không có hộp Accident đạt 0,30, 3 video có hộp nhưng chưa đạt ngưỡng đỉnh và 1 video chưa đạt điều kiện theo thời gian. Chưa thể lấy 7/44 làm tỷ lệ bỏ sót. Chẳng hạn video 8 quay trong cửa hàng.

**Kiểm tra trực tiếp** trên các đoạn của 7, 3, uEbscoDZhDM và 10. Video 7 cho thấy xe máy đi vào đường xe tải, rồi có vật nằm trên đường. Ở video 3, xe hai bánh bị khuất bên xe tải, sau đó cảnh được phát lại. Video uEbscoDZhDM có xe chở hàng nghiêng sau xe buýt. Video 10 chưa thấy rõ va chạm. Đây là nhận xét hình ảnh để ưu tiên duyệt, chưa thay thế nhãn kiểm chứng.

**Thử từng thay đổi** với cùng trọng số và ngưỡng thời gian. Lấy thêm 5.mp4 làm đối chứng vì đã có clip ở kích thước 640.

| Video | 640, conf 0,30 | 640, conf 0,05 | 960, conf 0,30 |
|---|---|---|---|
| 7.mp4 | 0 hộp trong 144 mẫu | 0 hộp | 6 hộp, nghi ngờ ở giây 8,0 |
| 3.mp4 | 10 hộp, không báo | 105 hộp, không báo | 243 hộp, 4 lần báo, lần đầu ở giây 1,9 |
| uEbscoDZhDM.mp4 | 0 hộp | 6 hộp, không báo | 2 hộp, không báo |
| 10.mp4 | Không báo | Chưa thử | Không báo |
| 5.mp4 | Nghi ngờ và xác nhận | Chưa thử | Xác nhận ở giây 10,5 |

**Quyết định.** Giữ `imgsz: 640` và `confidence: 0.30`. Giảm confidence riêng lẻ không khôi phục cảnh báo nào trong ba ca thử. Ở 960, hai video có lại cảnh báo, nhưng 3.mp4 báo sớm hơn mốc tham khảo 3,8 giây và có cả cảnh phát lại. Với 7.mp4, kết hợp 960 và 0,05 chỉ đưa báo nghi ngờ từ giây 8,0 về 7,8. Cần đối chiếu thêm video không tai nạn trước khi chuyển mặc định sang 960.

## Thử ngưỡng đỉnh trên 44 video

Giữ nguyên trọng số, 33.912 mẫu và các điều kiện khác. Thay riêng `detect.cameras.<loại camera>.peak` để xem số cảnh báo và kiểm tra những đoạn bị mất.

| Camera | Ngưỡng đã thử | Ngưỡng chọn | Xác nhận | Nghi ngờ | Không phát hiện | Clip |
|---|---|---:|---:|---:|---:|---:|
| CCTV | 0,45 / 0,55 / 0,60 / 0,65 / 0,72 | 0,60 | 23 | 6 | 6 | 61 |
| Dash | 0,50 / 0,76 / 0,78 / 0,80 | 0,78 | 8 | 0 | 1 | 21 |

Ở CCTV, mức 0,60 giảm hai clip so với 0,45. Mức 0,72 làm mất cảnh xe lật ở khoảng giây 2,2 của u6mIIiRku04. Với dash, mức 0,78 loại các cảnh báo trong cửa hàng ở video 8. Tăng lên 0,80 làm mất các mốc cần xem ở video 1 và 2.

Cần duyệt kỹ các video 9, 11 và G. Chưa đủ nhãn để kết luận về tỷ lệ bỏ sót hoặc báo giả. Lần thử tiếp theo nên giữ nguyên tập video, đổi một ngưỡng, chạy với `--out` riêng và đối chiếu bằng `--evaluate` sau khi duyệt.

## Kiểm tra sau khi chuyển sang main.py

Dùng lại dữ liệu suy luận của 44 video, đối chiếu bảng tổng hợp và từng bảng duyệt với lượt trước. Cả 82 clip có cùng tên, mốc cắt, mức cảnh báo và điểm tin cậy. Chạy lại mô hình trực tiếp trên 5.mp4 và 1.mp4 cho kết quả trùng bảng cũ. Cả ba clip xuất thử đều giải mã đủ khung.

---

## Lịch sử WIN/LOSS trên 18 video

Phần dưới lưu lại công việc trước khi chuyển sang quy trình hiện tại. Các tham số WIN/LOSS đã ngừng sử dụng.

**Mục tiêu** là tìm lại các tình huống giao thông bị bỏ sót, đưa cửa sổ 2 giây về gần diễn biến chính và hạn chế chọn nhầm cảnh ngoài phạm vi giao thông. Đợt này điều chỉnh quy tắc chấm điểm và cấu hình. Trọng số của `best.pt` được giữ nguyên.

**Kết quả quan sát được** là 15/18 video có đoạn đề xuất xem lại, so với 11/18 trước điều chỉnh. Năm video chuyển sang WIN và một video chuyển về LOSS. Bộ dữ liệu chưa có nhãn chuẩn nên 83,3% chỉ thể hiện tỷ lệ video có WIN. Chưa thể tính độ chính xác hoặc tỷ lệ bỏ sót.

### 1. Xác lập mốc so sánh

| Lượt chạy | Dữ liệu và vai trò |
|---|---|
| 25/12/2026, 19h16 | Thử trên A, B, C, D, E, G, H. Có 6/7 WIN. |
| 25/12/2026, 19h50 | Mốc trước điều chỉnh trên 18 video. HS đạt 12/18. Lượt HSV chạy lại toàn bộ, còn 11/18. |
| 26/12/2026, 14h35 | Chạy lại đủ 18 video. HS đạt 15/18, vượt ngưỡng 80% nên không cần chạy thêm V. |
| 26/12/2026, 14h36 | Chạy lại 1, 4, 5, 11 để kiểm tra mốc gần biên và loại camera. Dùng kết quả này cho bốn video trong bảng cuối. |

Lượt chạy riêng video 1 ngày 29/12 dùng để thử tải Drive. Không cộng lượt này vào tập 18 video.

### 2. Từ lỗi quan sát đến thay đổi thuật toán

#### Bước 1. Tách cảnh hậu quả khỏi thời điểm xảy ra sự việc

Trong thử nghiệm ban đầu trên 7 video, hệ thống chọn C tại giây 25,26 và D tại giây 129,46, khi hình ảnh đã chuyển sang hậu quả. Ở E, cảnh xe hỏng đứng yên và đoạn phỏng vấn cũng ảnh hưởng đến kết quả.

- Chuyển từ cửa sổ 3 giây, bước 1 giây, 3 mẫu/giây sang cửa sổ 2 giây, bước 0,25 giây, 4 mẫu/giây.
- Tăng ngưỡng điểm từ 0,60 lên 0,62. Đặt trọng số phiếu, chuyển động cục bộ và toàn ảnh lần lượt là 0,20, 0,62 và 0,18. Chuẩn hóa theo cảnh và ưu tiên đỉnh chuyển động gần tâm cửa sổ.
- Hạ thời gian mặt lớn xuất hiện liên tục từ 2 xuống 1,25 giây. Ở E, quy tắc mới loại thêm đoạn 90,16–92,26 giây, nâng tổng số khoảng bị loại lên 8.

Sau bước này, C chuyển về khoảng 14,25 giây và D về 7,64 giây. Hai mốc đã ổn định trước lượt so sánh 18 video.

#### Bước 2. Giữ WIN khi thử thêm kênh sáng

Ở video 2, HS chọn giây 15 với điểm 0,6873. Khi thêm V, một ranh giới cảnh xuất hiện khoảng giây 0,23. Lịch lấy mẫu thay đổi và điểm cao nhất giảm còn 0,4606. Ở G, việc chia nhỏ cảnh làm thay đổi mức chuẩn hóa, dẫn tới WIN tại giây 55 dù hình ảnh chỉ cho thấy dòng xe đang chạy.

Giữ ngưỡng kích hoạt lượt hai ở 80%. Khi cần, chỉ chạy HSV trên LOSS và dùng mức chuẩn hóa HS làm sàn. Khi thử riêng với HSV sau thay đổi, điểm của 8, 9 và G lần lượt là 0,6196, 0,4814 và 0,4795. Cả ba đều dưới 0,62.

#### Bước 3. Xử lý trường hợp không có phiếu dương

**Ví dụ xuyên suốt là video 7.** Khi xem lại hình ảnh, xe máy và xe tải tiến sát nhau tại giao lộ khoảng giây 7,6. Tuy nhiên, cả 51 cửa sổ đều có tỷ lệ phiếu dương bằng 0. Công thức ban đầu trả về 0 ngay khi không có phiếu, nên hạ ngưỡng từ 0,62 xuống 0,60 cũng không giúp tìm lại cảnh.

Bổ sung kiểm tra phương tiện ở 5 mẫu/giây. So các hộp cùng lớp qua nhiều khung trong cùng cảnh, kiểm tra khoảng cách và mức tiến sát. Sau đó ưu tiên cửa sổ có đỉnh gần tâm. Video 7 có 5 cửa sổ WIN, trong đó cửa sổ **6,5–8,5 giây** đạt điểm cao nhất 0,7408. Clip tổng hợp trải từ 2,5 đến 11,5 giây.

| Video | Cửa sổ có ít nhất một phiếu dương | Đỉnh trước kiểm tra giao thông | Đỉnh sau kiểm tra | Quan sát |
|---|---|---|---|---|
| 3 | 0/105 | 0,0000 | 0,7040 | Đoạn phát lại có xe máy sát xe tải. |
| 7 | 0/51 | 0,0000 | 0,7408 | Tình huống ở giao lộ nằm trong cửa sổ đã chọn. |
| 10 | 0/72 | 0,0000 | 0,8851 | Xe máy và xe buýt chồng hình, có thể khác làn. |

#### Bước 4. Kiểm tra cả báo nhầm và mốc bị lệch

| Dấu hiệu | Quyết định và kết quả |
|---|---|
| 6 có nhiều phiếu nhưng chuyển động yếu | Xét người tiến sát xe khi trung bình tỷ lệ phiếu đạt 0,75. Điểm từ 0,5774 lên 0,6992. Chưa rõ có va chạm. |
| 8 quay trong cửa hàng | Với nền ít đổi, yêu cầu ít nhất 2 mẫu có phương tiện. Loại 5 cửa sổ trên lượt HS, đỉnh từ 0,8675 về 0,6140. |
| 9 bị ghép nhầm người giữa các khung | Ghép theo cùng lớp và tâm gần nhất, giới hạn tốc độ và tỷ lệ kích thước. Điểm cuối 0,4814, giữ LOSS. |
| 1 chọn cảnh sau khi xe đã dừng | So chuyển động trước và sau đỉnh, chuyển mốc từ 26,700 về 7,500 giây. |
| 4 chọn quá sớm, 5 chọn lúc máy quay lia | Kiểm tra cặp xe sát đầu video và đỉnh chuyển động trước chuỗi phiếu mạnh sát cuối. Cửa sổ mới bao quát diễn biến cần xem ở cả hai video. |

Khi phân loại camera, bổ sung kiểm tra chuyển động đồng đều do quay màn hình và hướng dịch chuyển trong cảnh tối. Video 1 được xếp vào `dash_cam`, 5 vào `cctv`. Video 11 vẫn là `unknown` vì hai điểm quá gần nhau.

### 3. Kết quả đối chiếu từng video

Hai cột thời gian là **đầu cửa sổ WIN** theo giây trên video gốc. LOSS nghĩa là không có cửa sổ đạt ngưỡng. Cột điểm dùng giá trị cao nhất của lần xử lý cuối, kể cả video LOSS.

| Video | Trước | Sau | Điểm cuối | Nhận xét |
|---|---|---|---|---|
| 1 | 26,700 | 7,500 | 0,9344 | Xe máy đổ trước xe quay. |
| 2 | LOSS | 15,000 | 0,6873 | Trời mưa, cần gạt nước che hình. Cần xác minh. |
| 3 | LOSS | 24,748 | 0,7040 | Chọn đoạn phát lại. |
| 4 | 0,267 | 1,733 | 0,8403 | Cửa sổ mới chứa thời điểm xe máy gặp ô tô khoảng giây 3. |
| 5 | 12,267 | 7,267 | 0,8700 | Xe máy đổ cạnh xe đầu kéo, màn hình rung. |
| 6 | LOSS | 4,733 | 0,6992 | Người và xe máy tiến sát nhau. Cần xác minh. |
| 7 | LOSS | 6,500 | 0,7408 | Xe máy và xe tải ở giao lộ. |
| 8 | LOSS | LOSS | 0,6140 | Trong cửa hàng, ngoài phạm vi giao thông. |
| 9 | LOSS | LOSS | 0,4814 | Người khuất sau xe tải. Chưa thấy rõ va chạm. |
| 10 | LOSS | 1,267 | 0,8851 | Cần xác minh khoảng cách thật giữa các xe. |
| 11 | 2,733 | 2,733 | 0,8410 | Xe máy bốc đầu, chưa xác nhận va chạm. |
| A | 18,754 | 18,754 | 0,6394 | Chỉ có 12,5% phiếu dương. Cần xác minh. |
| B | 6,740 | 7,241 | 0,7206 | Giữ kết quả HS. |
| C | 14,248 | 14,248 | 0,8656 | Giữ mốc trước cảnh hậu quả. |
| D | 7,641 | 7,641 | 0,8750 | Giữ mốc trước cảnh hậu quả. |
| E | 88,088 | 88,088 | 0,7690 | Cắt ngắn phần sau để tránh phỏng vấn. |
| G | 55,000 | LOSS | 0,4913 | Chưa thấy va chạm rõ ở giây 55 và 208. |
| H | 16,850 | 16,750 | 0,9498 | Giữ kết quả HS. |

### 4. Kiểm tra độ ổn định

Trên dữ liệu đã trích, thử mọi tổ hợp của hai nhóm tham số sau.

| Tham số | Ba giá trị đã thử | Giá trị giữ lại |
|---|---|---|
| `traffic.max_gap` | 0,040 · 0,045 · 0,050 | 0,045 |
| `traffic.min_approach` | 0,020 · 0,025 · 0,030 | 0,025 |

Cả 9 tổ hợp giữ nguyên nhãn và mốc chọn trên 18 video. Đã xem lại clip và biểu đồ của 1 và 7, kiểm tra hai clip đã căn mốc của 4 và 5. Kết quả cho thấy hai ngưỡng ít nhạy với thay đổi nhỏ trên chính bộ dữ liệu này. Các cảnh có xe che nhau, camera rung hoặc thiếu ánh sáng vẫn cần kiểm tra riêng.

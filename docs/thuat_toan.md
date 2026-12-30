# Thuật toán phát hiện và phân tích sự kiện giao thông

[Quy trình vận hành](quy_trinh.md) · [Quá trình tinh chỉnh](tinh_chinh.md) · [Cấu hình](../config.yaml)

Hệ thống trả lời hai câu hỏi theo thứ tự. **Đoạn nào cần xem lại?** Điểm WIN/LOSS và kiểm tra giao thông quyết định mốc `t`. **Trước đoạn đó đã xảy ra chuyển động gì?** Loại camera quyết định cách theo dõi. Optical Flow và ByteTrack chạy sau khi chọn `t`, nên kết quả theo dõi không tự thay đổi mốc đã chọn.

Các công thức dưới đây dùng giá trị hiện tại trong cấu hình. Số thập phân trong công thức dùng dấu chấm. Các khoảng thời gian có dạng `[a, b)`, gồm mốc đầu và dừng ngay trước mốc cuối.

## 1. Chuẩn hóa và xác định đoạn hợp lệ

Với nguồn thấp hơn 720 px, FFmpeg dùng Lanczos để tăng chiều cao lên 720 px, giữ tỷ lệ ảnh và FPS. Bộ lọc unsharp mask dùng nhân 5 × 5 và hệ số 0,8. Nguồn đã đủ độ phân giải được giữ nguyên. Kích thước ảnh dùng để phân tích có thể nhỏ hơn kích thước video xuất.

### Tách cảnh theo màu

Thu mỗi khung về 384 × 216 px rồi chuyển sang HSV. H biểu thị sắc màu, S biểu thị độ bão hòa và V biểu thị độ sáng. Lượt đầu lập histogram hai chiều H–S với 30 × 32 ô. Khoảng cách Bhattacharyya giữa hai histogram liên tiếp là `scene_diff`. Khi giá trị này đạt 0,40, khung hiện tại mở đầu một cảnh mới.

Nếu nhóm video đạt dưới 80% WIN ở lượt đầu, các LOSS hợp lệ được thử lại bằng histogram H–S–V với 30 × 32 × 16 ô. Thêm V giúp phân biệt các cảnh có màu gần nhau nhưng khác độ sáng, đồng thời có thể tạo thêm ranh giới khi ánh sáng thay đổi.

### Loại đoạn nghi có người dẫn

YuNet tìm mặt mỗi 0,25 giây. Một mẫu được đánh dấu nếu có mặt đạt độ tin cậy 0,76 và chiếm ít nhất 0,9% diện tích khung. Các khoảng đánh dấu cách nhau tối đa 0,5 giây được ghép lại. Giữ các khoảng dài từ 1,25 giây rồi mở rộng 0,25 giây ở mỗi đầu để loại khỏi vùng chấm điểm.

Khuôn mặt lớn kéo dài chỉ là dấu hiệu gián tiếp. Người đi đường đứng gần camera cũng có thể bị loại. Khi thiếu một cảnh, cần kiểm tra các khoảng bị loại trong kết luận trước khi đổi ngưỡng WIN.

## 2. Tạo cửa sổ và tính điểm ban đầu

Chỉ xét cửa sổ nằm trọn trong một đoạn hợp lệ. Độ rộng bằng `round(2 × FPS)` khung, bước trượt xấp xỉ 0,25 giây. Chương trình xét thêm cửa sổ sát cuối đoạn nếu bước trượt chưa tới đó. Các cửa sổ chồng nhau dùng lại dự đoán của cùng một khung.

### Phiếu từ mô hình

Mô hình `best.pt` lấy khoảng 4 mẫu mỗi giây. Với mô hình phân loại, dùng điểm của hai lớp. Với mô hình phát hiện, dùng độ tin cậy cao nhất của từng lớp, mặc định bằng 0 nếu không có hộp tương ứng.

```text
d = điểm lớp tai nạn − điểm lớp bình thường
phiếu dương khi d > 0 và d ≥ 0.10
v = số phiếu dương / tổng số mẫu trong cửa sổ
```

Một cửa sổ 8 mẫu có 2 phiếu dương sẽ có `v = 0.25`. Khi `v = 0`, điểm ban đầu bằng 0. Bước kiểm tra giao thông ở mục 3 vẫn có thể đề xuất sự kiện.

### Chuyển động cục bộ và toàn ảnh

Đổi ảnh về mức xám 192 × 108 px và lấy trị tuyệt đối của hiệu hai khung liên tiếp. Từ ảnh sai khác, tính trung bình toàn ảnh và trung bình từng ô trên lưới 12 × 6. Bỏ qua sai khác tại khung đầu cửa sổ để tránh dùng khung nằm ngoài cửa sổ.

| Ký hiệu | Ý nghĩa |
|---|---|
| `G` | Đỉnh của giá trị trung bình toàn ảnh trong cửa sổ |
| `L` | Đỉnh của ô thay đổi mạnh nhất trong cửa sổ |
| `P90` | Phân vị 90 của chuỗi giá trị ô mạnh nhất trong cả đoạn hợp lệ |
| `S` | Mức chuẩn hóa cục bộ, bằng `max(46, 1.85 × P90)` |
| `e` | Độ lệch giữa đầu cửa sổ đang xét và đầu cửa sổ lý tưởng, chia cho nửa độ rộng cửa sổ |

Vị trí lý tưởng đặt đỉnh cục bộ vào giữa cửa sổ, trong giới hạn của cảnh. Khi chạy lại với V, `S` phải ít nhất bằng mức chuẩn hóa HS lớn nhất trên cùng khoảng. Nhờ đó, việc chia một cảnh thành các đoạn ngắn ít chuyển động không tự làm tăng mạnh điểm.

Với cửa sổ có phiếu dương và các trọng số mặc định có tổng bằng 1, điểm được tính như sau.

```text
V_căn = v × (1 − 0.90 × e²)
điểm = 0.20 × V_căn + 0.62 × min(L / S, 1) + 0.18 × min(G / 30, 1)²
```

Nếu thay trọng số, chương trình chia tổng có trọng số cho tổng các trọng số. Khi `v ≤ 0.25` và mọi `d < 0.75`, nhân điểm với 0,70. Nếu cả đoạn hợp lệ ngắn hơn 4 giây, nhân tiếp với 0,60.

### Dấu hiệu dừng đột ngột

Nếu có phiếu dương và đủ 2 giây ở mỗi phía trong cùng đoạn, tính trung vị chuyển động toàn ảnh trước và sau cửa sổ, lần lượt là `B` và `A`. Chỉ xét khi `B ≥ 3`, `A ≤ 0.6`, `B ≥ 10 × A`, `G ≥ 9` và `L ≥ 36`.

```text
điểm_dừng = (1 − A / B) × (1 − 0.22 × z²)
```

Ở đây `z` là khoảng lệch của đỉnh toàn ảnh so với tâm cửa sổ, tính theo nửa độ rộng. Chọn giá trị lớn hơn giữa điểm đã điều chỉnh và điểm dừng. Quy tắc này giúp ưu tiên thời điểm xe đang chạy rồi dừng mạnh.

## 3. Kiểm tra giao thông và chọn mốc

Ngưỡng WIN là **0,62**. Khi `traffic.enabled` được bật, YOLOv8s lấy mẫu ở tốc độ mục tiêu 5 khung/giây tại những đoạn cần kiểm tra. Các nhánh dưới đây chạy theo thứ tự.

| Điều kiện | Cách xử lý |
|---|---|
| Có WIN và trung vị chuyển động toàn ảnh của video ≤ 1,2 | Yêu cầu ít nhất 2 mẫu có phương tiện đạt độ tin cậy 0,30 trong cửa sổ mở rộng 1 giây mỗi phía. Cửa sổ thiếu bằng chứng bị đưa về 0. |
| Còn WIN sát đầu video, nền ít đổi | Tìm xe hai bánh tiến sát xe lớn hoặc ô tô gần đầu video. Chỉ tăng điểm cho cửa sổ có tỷ lệ phiếu từ 0,75. |
| Còn WIN sát cuối video, máy quay chuyển động mạnh | Tìm đỉnh sớm hơn trong khoảng xét ngược, kiểm tra có xe và có chuỗi phiếu mạnh theo sau. |
| Không còn WIN và mọi cửa sổ đều có 0 phiếu dương | Tìm xe hai bánh tiến sát xe buýt hoặc xe tải. |
| Không còn WIN và trung bình tỷ lệ phiếu của các cửa sổ ≥ 0,75 | Tìm người tiến sát xe hai bánh hoặc xe lớn. Chỉ xét nâng điểm ở cửa sổ có tỷ lệ phiếu từ 0,75. |
| Không còn WIN và trung bình tỷ lệ phiếu nằm giữa 0 và 0,75 | Giữ LOSS. |

### Cách đo hai đối tượng tiến sát nhau

Chuẩn hóa tọa độ ngang theo chiều rộng và tọa độ dọc theo chiều cao ảnh. Trong cùng một cảnh, so cặp hiện tại với các mẫu trước đó từ 0,18 đến 0,65 giây. Với từng đối tượng, chọn hộp cùng lớp có tâm gần nhất. Loại trường hợp dịch chuyển quá nhanh hoặc chiều rộng, chiều cao thay đổi quá 2,3 lần.

Gọi `g` là khoảng cách ngắn nhất giữa hai hộp hiện tại. Gọi `r0` và `r1` là vectơ nối hai tâm ở mẫu trước và mẫu hiện tại. Mức tiến sát `a` bằng độ dài `r0` trừ khoảng cách ngắn nhất từ gốc tọa độ tới đoạn thẳng nối `r0` và `r1`. Cách tính này xét cả lúc hai xe đi ngang qua nhau giữa hai mẫu.

Chỉ giữ cặp thỏa `g ≤ 0.045` và `a ≥ 0.025`. Với `c` là độ tin cậy trung bình của bốn hộp ở hai thời điểm, điểm cặp mặc định là

```text
P = 0.40 × (1 − g / 0.045) + 0.35 × min(a / 0.07, 1) + 0.25 × c
```

Chương trình ưu tiên đỉnh gần tâm cửa sổ bằng hệ số `1 − 0.40 × z²`, với `z` tính từ vị trí đỉnh đang xét. Nhánh gần đầu video còn cộng hỗ trợ từ phiếu mô hình trước khi áp dụng hệ số này. Chỉ thay điểm khi đề xuất cao hơn điểm hiện có.

**Quyết định cuối.** Cửa sổ đạt ngưỡng là WIN. Trong các WIN, chọn điểm cao nhất, nếu bằng nhau thì ưu tiên trung bình `d` lớn hơn. Mốc `t` là khung đầu cửa sổ chia cho FPS. Một cặp xe ở hai làn khác nhau vẫn có thể chồng hình, nên điểm cao cần được đối chiếu với clip.

## 4. Phân loại camera và xét ngược

Lấy mẫu cách nhau khoảng 0,2 giây từ tối đa 20 giây trước `t` đến hết cửa sổ, giới hạn trong cảnh hợp lệ. Dùng chuyển động điểm ảnh, vùng trời, màu mặt đường và độ ổn định của 20% dưới ảnh để tính điểm trung bình qua nhiều cặp khung.

| Loại | Trọng số mặc định |
|---|---|
| `dash_cam` | Nền chuyển động 0,45 · thấy trời 0,30 · vùng capo ổn định khi nền chuyển động 0,15 · mặt đường 0,10 |
| `cctv` | Nền đứng yên 0,40 · ít trời 0,35 · mặt đường 0,10 · chuyển động ngang 0,15 |

Chương trình điều chỉnh dấu hiệu khi trời tối hoặc nhiều điểm cùng dịch chuyển do quay lại màn hình. Nếu có dưới 3 cặp đặc trưng hợp lệ hoặc hai điểm chênh dưới 0,15, gán `unknown`. Có thể ép loại bằng `camera.force_type`. Độ tin cậy hiển thị là điểm theo quy tắc.

Khung hình từ tối đa `t − 4` đến `t` được đọc vào bộ đệm rồi duyệt ngược, dừng ở ranh giới cảnh.

- **Dashcam.** Che vùng capo, chọn điểm đặc trưng và theo dõi bằng Lucas–Kanade. Ước lượng phép biến đổi affine bằng RANSAC rồi trừ chuyển động chung. `flow_mag` là phân vị 95 của độ dịch chuyển còn lại. Đánh dấu tâm cụm khi có đủ điểm lệch trong cùng ô và độ lớn vượt trung vị cộng 1,6 lần độ lệch tuyệt đối trung vị.
- **CCTV.** YOLOv8s phát hiện phương tiện, ByteTrack nối các hộp thành quỹ đạo có ID. Tốc độ bằng khoảng cách giữa hai tâm chia cho thời gian, với khoảng làm trơn mục tiêu 0,2 giây. Đây là tốc độ trên ảnh tính bằng px/s. Muốn suy ra km/h cần thêm dữ liệu hiệu chuẩn.
- **Unknown.** Giữ mốc WIN và clip, ghi cảnh báo rồi bỏ qua theo dõi.

## 5. Đọc dữ liệu theo khung hình

| Cột CSV | Cách hiểu |
|---|---|
| `frame`, `time_s` | Khung đánh số từ 0 và thời gian theo FPS. Nguồn có FPS biến thiên có thể lệch nhẹ so với dấu thời gian thực. |
| `scene_id`, `scene_diff` | Số cảnh theo histogram và mức khác biệt với khung trước. |
| `winloss_score`, `winloss_label` | Chỉ ghi tại khung đầu của cửa sổ. Ô trống không đồng nghĩa với LOSS. |
| `camera_type` | Loại camera được chọn cho sự kiện. Nếu không có WIN, camera chưa được xét. |
| `flow_mag`, `x`, `y` | Với dashcam, độ dịch chuyển tính bằng px/khung và tâm cụm trên ảnh chuẩn hóa nếu đủ điều kiện. |
| `track_id`, `x`, `y`, `speed` | Với CCTV, ID, tâm hộp trên video sau chuẩn hóa độ phân giải và tốc độ px/s. Một khung có thể có nhiều dòng khi có nhiều xe. |

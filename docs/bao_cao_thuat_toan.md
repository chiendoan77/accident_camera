# Phát hiện tai nạn giao thông trong video CCTV và camera hành trình

**Báo cáo thực nghiệm · YOLOv8s và cửa sổ trượt `accident_2s`**

> **Kết quả trên video.** Trên 44 video dài tổng cộng 56 phút 29,55 giây, hệ thống tạo **160 cảnh báo ở 27 video**. Yêu cầu ba mẫu liên tiếp giảm **65,74% số lần báo** so với báo ngay từ mẫu đầu tiên. Chưa có nhãn sự kiện đã xác minh để đo số vụ bỏ sót và số lần báo sai.
>
> **Kết quả trên ảnh.** Roboflow ghi nhận **mAP@50 đạt 98,6% và F1 đạt 98,2% trên Test**. Trong lịch sử huấn luyện YOLOv8s của dự án, `best.pt` đạt **mAP@50–95 bằng 95,779% trên Validation**. Mục 5.1 trình bày riêng từng nguồn để phân biệt kết quả phát hiện hộp trên ảnh với khả năng phát hiện một vụ tai nạn trong video.

## 1. Tổng quan bài toán

### 1.1. Bối cảnh và mục tiêu

Người duyệt video giao thông cần biết **đoạn nào đáng xem, vì sao hệ thống báo và điều gì xảy ra trước đó**. Một hộp có độ tin cậy cao trong một khung có thể xuất hiện khi xe che nhau, đi sát nhau hoặc khi hình ảnh bị nhiễu. Hệ thống kiểm tra sự xuất hiện liên tiếp của lớp `Accident`, sau đó trích đoạn để người dùng xem lại.

| Thành phần | Quy định hiện tại |
|---|---|
| Đầu vào | Video MP4, AVI, MOV hoặc MKV. Loại camera lấy từ thư mục `cctv`, `dash` hoặc tham số `--cam`. CCTV có thể kèm vùng quan tâm (ROI) theo tọa độ pixel. |
| Quyết định | Báo khi có 3 mẫu liên tiếp trong cửa sổ 2 giây, mỗi mẫu có ít nhất một hộp `Accident` đạt 50% trở lên. |
| Mỗi lần báo | Một MP4 chỉ chứa cửa sổ 2 giây và một MP4 tổng hợp tối đa 9 giây, gồm 4 giây trước, 2 giây cảnh báo và 3 giây sau. |
| Mỗi video | Một PNG dạng đường và hai CSV dùng chung cho mọi lần báo. Video không có cảnh báo vẫn có đủ ba tệp này. |
| Cả lượt xử lý | Một bảng tổng hợp kết luận và một bảng ghi mốc sự kiện để đối chiếu. |

### 1.2. Phạm vi và ràng buộc

- Hệ thống xử lý tệp có sẵn trên máy. Chương trình quét xong từng video rồi mới tổng hợp sự kiện và cắt clip. Chưa có cam kết về độ trễ cảnh báo trực tiếp.
- Loại camera do người dùng hoặc cấu trúc thư mục cung cấp. ROI chỉ phù hợp khi góc quay và kích thước ảnh thống nhất.
- Máy phải đủ bộ nhớ cho lô ảnh suy luận và đủ dung lượng để lưu các cặp MP4. Hai cảnh báo gần nhau có thể tạo các clip chứa nhiều khung trùng nhau.
- Kết quả là đề xuất để người xem kiểm tra. Một lần báo gắn với một chuỗi phát hiện. Một vụ có thể sinh nhiều chuỗi và một video không báo vẫn có thể chứa tai nạn.

## 2. Dữ liệu và tiền xử lý

### 2.1. Dữ liệu ảnh dùng cho mô hình

Theo người thực hiện, dự án tạo bản sao (fork) từ một bộ ảnh công khai của tác giả khác trên Roboflow, tải bản v7 và dùng [`data.yaml`](https://drive.google.com/file/d/1hFgwHk0HkKnBZeYJPxwFm_bBPJ0Mlt6T/view?usp=drivesdk) trong `roboflow_v7/yolov8` để huấn luyện `best.pt`. README đi kèm bản tải ghi tên **Road Accident v1**. Báo cáo giữ cả hai định danh để người đọc truy lại đúng bản dữ liệu. Theo [thông tin bản xuất](https://drive.google.com/file/d/12S6nL6JUNMpIZpeAYb6Uh7u38Zsayzxc/view?usp=drivesdk), dữ liệu gồm 6.153 ảnh, nhãn ở định dạng YOLOv8, đã tự chỉnh hướng theo EXIF và không tăng cường ngay tại bước xuất.

| Tập | Ảnh | Tệp nhãn | Tỷ lệ | Mục đích |
|---|---:|---:|---:|---|
| [Train](https://drive.google.com/drive/folders/1EOvCiWjPM6E4idV5UqlvIai6PHxCOlLT) | 4.283 | 4.283 | 69,61% | Cập nhật trọng số |
| [Validation](https://drive.google.com/drive/folders/1Jp7Tbaz4wkmsxhWKqEZUTJSjCTIa58dX) | 1.237 | 1.237 | 20,10% | Theo dõi chất lượng theo epoch và chọn checkpoint |
| [Test](https://drive.google.com/drive/folders/1rGicSKcuDH9dGWdaaMhcrvdtzUjaS02y) | 633 | 633 | 10,29% | Đánh giá độc lập khi đã khóa mô hình và ngưỡng |
| **Tổng** | **6.153** | **6.153** | **100%** | |

Số ảnh ở cả ba tập khớp với ảnh chụp giao diện Roboflow. Giao diện làm tròn tỷ lệ Train, Validation và Test thành **70%, 20% và 10%**. Bảng trên tính tỷ lệ từ số ảnh thực tế của từng tập.

Đã đối chiếu tên ảnh và tệp nhãn trong từng tập. Có **1 tệp nhãn Test rỗng**. Đây có thể là ảnh nền hợp lệ hoặc ảnh thiếu nhãn, cần mở ảnh để xác minh. Số tệp nhãn chưa cho biết số hộp trên mỗi lớp. Vì vậy chưa thể kết luận hai lớp cân bằng.

Kiểm tra sơ bộ không thấy tên ảnh đầy đủ trùng giữa các tập. Sau khi bỏ hậu tố `.rf.…`, có 48 tổ hợp tên gốc và kích thước tệp trùng giữa Train và Validation, 16 giữa Train và Test, 12 giữa Validation và Test. Đây là các trường hợp nên kiểm tra nội dung ảnh và video nguồn trước khi khẳng định tính độc lập của tập Test.

### 2.2. Khám phá 44 video chạy thử

Bộ video nằm trong `thuat_toan/video_input`. Theo người thực hiện, nhóm video có tên dài gồm nhiều ký tự được tải từ một nguồn chia sẻ trên Zalo. Có 26 tên tệp trùng với [danh mục 230 video của dự án](https://drive.google.com/file/d/1FmIjvaIqnnecx2s-B0ZpIJ6SPMEpbw6p/view?usp=drivesdk). Chỉ dựa vào tên tệp thì chưa xác nhận được nguồn gốc hay mức trùng lặp với ảnh huấn luyện. Các video này đã được dùng để xem lỗi và chỉnh quy tắc, do đó báo cáo coi đây là **bộ thử nghiệm phát triển**.

| Đại lượng | CCTV | Dashcam | Tổng |
|---|---:|---:|---:|
| Video | 35 | 9 | 44 |
| Thời lượng (giây) | 2.545,21 | 844,34 | 3.389,55 |
| Trung vị thời lượng (giây) | 45,15 | 61,50 | 45,94 |
| Khung được lấy mẫu | 5.591 | 2.184 | 7.775 |
| Mẫu có điểm Accident ≥ 0,50 | 1.142 | 522 | 1.664 |
| Video có mốc tham khảo | 16 | 7 | 23 |
| Video có mốc tai nạn đã kiểm chứng | 0 | 0 | 0 |

CCTV chiếm 79,55% số video. Thời lượng dao động từ 6,60 đến 300,03 giây. FPS nguồn nằm trong khoảng 20–30. Có 27 video được lấy 2 mẫu/giây và 17 video được lấy 3 mẫu/giây. Các cảnh quay lại màn hình, phát lại vụ việc, che khuất và video trong cửa hàng làm việc diễn giải kết quả khó hơn. Cần phân tích riêng theo camera và thời lượng.

Trong 2.184 mẫu dashcam có 46 giá trị chuyển động để trống. Nguyên nhân có thể là mẫu đầu tiên, đổi cảnh hoặc thiếu điểm bám ảnh. Khi tổng hợp, giữ các ô này ở trạng thái thiếu dữ liệu để phân biệt với chuyển động bằng 0.

### 2.3. Biểu diễn đầu vào và đặc trưng

| Lớp dữ liệu | Biểu diễn và xử lý |
|---|---|
| Ảnh đầu vào | 3 kênh RGB. Bộ dự đoán Ultralytics đổi BGR sang RGB, điều chỉnh kích thước có đệm theo tỷ lệ ảnh, chuyển sang tensor và chia giá trị pixel cho 255. `imgsz=640` là kích thước tham chiếu. [Tiền xử lý Ultralytics](https://docs.ultralytics.com/reference/engine/predictor/). |
| Hộp phát hiện | Mỗi hộp ở bước suy luận có 4 tọa độ, 1 điểm tin cậy và 1 mã lớp. Mô hình học đặc trưng trực tiếp từ ảnh. |
| Quyết định theo thời gian | Mỗi mẫu dùng 1 điểm Accident cao nhất sau lọc ROI, kèm thời điểm lấy mẫu. Trạng thái gồm số mẫu liên tiếp và cờ `accident_2s`. |
| Phát hiện đổi cảnh | Thu nhỏ về 160 × 90, tính histogram H–S gồm 30 × 32 = 960 ô và so tương quan giữa hai mẫu. Mức dưới 0,40 làm khởi động lại theo dõi hình ảnh. |
| Tín hiệu giải thích | CCTV ghi số vùng và danh sách ID. Dashcam ghi một giá trị chuyển động dư trên mỗi mẫu hợp lệ. |

Các bước tăng cường ở **lúc huấn luyện** được ghi riêng trong mục 4. Cấu hình này độc lập với bước xuất dữ liệu từ Roboflow.

## 3. Cơ sở lý thuyết và thuật toán

### 3.1. Vì sao dùng YOLOv8s và kiểm tra liên tiếp?

Cần biết vùng nào có dấu hiệu tai nạn để lọc theo ROI và xem sự thay đổi vị trí. Mô hình phát hiện hộp đáp ứng cả hai yêu cầu này, trong khi phân loại toàn khung chỉ trả về nhãn cho cả ảnh. Dự án có sẵn trọng số YOLOv8s đã tinh chỉnh trên hai lớp. Kiểm tra chuỗi thời gian cho phép điều chỉnh ngưỡng cảnh báo bằng CSV mà không phải huấn luyện lại mạng.

Lựa chọn này có đánh đổi. Yêu cầu nhiều mẫu liên tiếp giảm số cảnh báo ngắn nhưng cũng dễ mất sự kiện thoáng qua. Mục 5 đo mức thay đổi số lần báo trên cùng các khung đã suy luận.

### 3.2. Kiến trúc và luồng xử lý

Theo cấu trúc đọc từ `best.pt`, mạng có **11.136.374 tham số**, hai lớp `0 = Accident`, `1 = No Accident` và ba mức phát hiện với bước lấy đặc trưng 8, 16 và 32 pixel. Kiến trúc tuân theo thiết kế [YOLOv8 của Ultralytics](https://docs.ultralytics.com/models/yolov8/).

```mermaid
flowchart TD
    A["Video và loại camera"] --> B["Giải mã và lấy mẫu theo FPS"]
    B --> C["YOLOv8s · Conv, C2f, SPPF"]
    C --> D["Ghép đặc trưng đa tỷ lệ · Upsample, Concat, C2f"]
    D --> E["Detect · ba mức P3, P4, P5"]
    E --> F["Lọc Accident và ROI · lấy điểm lớn nhất"]
    F --> G["Cửa sổ 2 giây · kiểm tra 3 mẫu liên tiếp"]
    G -->|Đủ chuỗi| H["Đánh dấu giây báo và cắt hai MP4"]
    G -->|Chưa đủ| I["Chờ mẫu kế tiếp"]
    F --> J["CCTV · ghép hộp theo IoU"]
    B --> K["Dashcam · optical flow"]
    G --> L["CSV Accident và biểu đồ"]
    J --> M["CSV chuyển động"]
    K --> M
    M --> L
```

**Backbone** dùng các khối Conv và C2f để trích đặc trưng, SPPF để tổng hợp ngữ cảnh. **Neck** tăng kích thước và ghép các bản đồ đặc trưng ở độ phân giải khác nhau. **Head** dự đoán vị trí hộp và điểm lớp theo thiết kế không dùng hộp neo định sẵn. Với ảnh đệm 640 × 640, ba lưới có kích thước 80 × 80, 40 × 40 và 20 × 20.

### 3.3. Huấn luyện bộ phát hiện

Dựa trên hệ số trong checkpoint và cách triển khai [hàm mất mát của Ultralytics](https://docs.ultralytics.com/reference/utils/loss/), ba thành phần chính có dạng

$$
\mathcal L = 7.5\,\mathcal L_{\text{box}}
             +0.5\,\mathcal L_{\text{cls}}
             +1.5\,\mathcal L_{\text{DFL}}.
$$

- **Box** dùng sai số dựa trên CIoU, có xét mức chồng lấp, khoảng cách tâm và tỷ lệ cạnh của hai hộp.
- **Classification** dùng binary cross-entropy trên logits để học điểm lớp.
- **Distribution Focal Loss** học phân phối khoảng cách từ điểm tham chiếu tới bốn cạnh hộp. Đầu phát hiện có `reg_max=16`. [Li và cộng sự, 2020](https://arxiv.org/abs/2006.04388).

Mạng được tối ưu bằng **AdamW**, tách bước suy giảm trọng số khỏi cập nhật theo gradient thích nghi. [Loshchilov và Hutter, 2019](https://arxiv.org/abs/1711.05101). Các trọng số loss chỉ dùng khi huấn luyện. Khi chạy video, chương trình so trực tiếp điểm Accident với ngưỡng đã cấu hình.

### 3.4. Quy tắc cảnh báo `accident_2s`

Gọi $F$ là FPS của video. Tốc độ lấy mẫu $r$ theo cấu hình hiện tại là

$$
r=\min\left(F,\ \max\left(1,\left\lfloor F/10\right\rfloor\right)\right).
$$

Do phép lấy phần nguyên, video 30 FPS cho 3 mẫu/giây, còn 29,97 FPS cho 2 mẫu/giây. Trong 2 giây, hai video này lần lượt có khoảng 6 và 4 mẫu. Số mẫu liên tiếp cần đạt vẫn là **3** trong cả hai trường hợp.

Gọi $B_i$ là tập hộp Accident hợp lệ ở mẫu $i$. Nếu có ROI, trung điểm cạnh dưới hộp phải nằm trong hoặc trên biên ROI. Đặt

$$
s_i=\max\bigl(\{p_b:b\in B_i\}\cup\{0\}\bigr),\qquad
h_i=\mathbf{1}\{B_i\ne\varnothing\ \land\ s_i\geq0.50\}.
$$

1. Duy trì đuôi chuỗi các mẫu đạt liên tiếp trong khoảng $(t_i-2,t_i]$, tối đa $\lceil 2r\rceil$ mẫu.
2. Xóa chuỗi khi $h_i=0$. Nếu khoảng cách hai mẫu vượt $1/r+1/F$ giây, bắt đầu lại chuỗi tại mẫu mới.
3. Khi độ dài chuỗi lần đầu đạt 3, ghi giây báo $t_i$. Các mẫu tiếp theo trong cùng chuỗi không tạo thêm cảnh báo. Sau khi chuỗi bị ngắt, cần đủ 3 mẫu mới để báo tiếp.

Một mẫu có nhiều hộp vẫn chỉ đóng góp một lần. Chuỗi 55%, 50%, 64% báo ở mẫu thứ ba. Chuỗi 80%, 49%, 90%, 88% chưa đủ. Quy tắc không trừ điểm `No Accident` và không yêu cầu ba hộp có cùng ID.

### 3.5. Phân tích chuyển động và cắt video

**CCTV.** Với hộp hiện tại $A$ và hộp đang theo dõi $B$, tính $\mathrm{IoU}(A,B)=|A\cap B|/|A\cup B|$. Hộp được ghép với ID còn trống có IoU lớn nhất nếu đạt 0,30. Nếu không đạt thì cấp ID mới. ID này biểu diễn vùng Accident. Không thể dùng số ID để suy ra số xe gặp nạn.

**Dashcam.** Bỏ 20% phía dưới ảnh, thu vùng còn lại về chiều rộng 320 pixel, tìm tối đa 180 điểm và theo dõi bằng [Lucas–Kanade dạng tháp ảnh](https://docs.opencv.org/4.x/d4/dee/tutorial_optical_flow.html). Gọi $\Delta p_j$ là dịch chuyển của điểm $j$, $\Delta t$ là khoảng thời gian giữa hai mẫu và $W$ là chiều rộng ảnh phân tích. Chỉ số chuyển động dư là

$$
v=\frac{100}{W\Delta t}\,P_{90}\left(\left\|\Delta p_j-\operatorname{median}_k(\Delta p_k)\right\|_2\right).
$$

Đơn vị là phần trăm chiều rộng ảnh mỗi giây. Phép trừ trung vị giảm dịch chuyển chung theo hai trục. Xoay camera, thay đổi phối cảnh và rung mạnh vẫn có thể làm $v$ tăng. Cả hai tín hiệu chuyển động chỉ phục vụ kiểm tra và vẽ biểu đồ.

**Cắt video.** Với thời lượng nguồn $D$ và giây báo $t$, đặt $b=\min(D,\max(2,t+1/F))$ và $a=\max(0,b-2)$. Clip ngắn lấy $[a,b)$ để chứa cả khung kích hoạt. Clip tổng hợp lấy $[\max(0,a-4),\min(D,b+3))$. Nếu không đủ nguồn, CSV ghi phần thiếu. Khi đủ nguồn, giây 4–6 của clip tổng hợp trùng với clip 2 giây.

## 4. Thiết lập thực nghiệm

### 4.1. Môi trường

| Hạng mục | Máy chạy suy luận và kiểm thử |
|---|---|
| Hệ điều hành | Windows 11, Python 3.13.5 |
| CPU | Intel Core i5-12500H, 12 nhân vật lý, 16 luồng |
| GPU | NVIDIA GeForce RTX 4060 Laptop GPU, khoảng 8 GiB VRAM |
| RAM | 15,73 GiB do hệ điều hành nhận diện |
| Học sâu | PyTorch 2.14.1+cu126, torchvision 0.29.1+cu126, CUDA 12.6, Ultralytics 8.4.253 |
| Xử lý ảnh và xuất kết quả | OpenCV 5.1.0.95, NumPy 2.5.5, Matplotlib 3.11.2, imageio-ffmpeg 0.8.2, PyYAML 6.0.5 |

**Môi trường huấn luyện.** Theo người huấn luyện, mô hình chạy trên **Google Colab bản miễn phí với GPU NVIDIA T4**. Checkpoint ghi Ultralytics 8.4.225 và đường dẫn dữ liệu trên Google Drive. Dung lượng RAM của phiên Colab chưa được ghi nhận. Cấu hình RTX 4060 và 15,73 GiB RAM trong bảng trên thuộc máy chạy suy luận.

### 4.2. Siêu tham số và cách tinh chỉnh

| Nhóm | Tham số | Giá trị |
|---|---|---|
| Khởi tạo | Trọng số, seed, deterministic | `yolov8s.pt` đã huấn luyện trước, 0, bật |
| Huấn luyện | Kích thước tham chiếu, batch, workers | 640 px, 16 ảnh, 8 |
| Lịch huấn luyện | Mục tiêu, patience, warm-up | 100 epoch, 20 epoch, 3 epoch |
| Tối ưu | AdamW, `lr0`, `lrf` | 0,001667 và hệ số LR cuối 0,01 |
| Chính quy hóa | `momentum`, `weight_decay`, AMP | 0,937, 0,0005, bật AMP |
| Tăng cường màu | `hsv_h`, `hsv_s`, `hsv_v` | 0,015, 0,7, 0,4 |
| Tăng cường hình học | `translate`, `scale`, `fliplr` | 0,1, 0,5, 0,5 |
| Ghép ảnh | `mosaic`, `close_mosaic`, `mixup` | 1,0, 10 epoch cuối theo cấu hình, 0 |
| Suy luận | Kích thước tham chiếu, batch, luồng OpenCV | 640 px, 8 ảnh, 2 luồng |
| Quyết định | `confidence`, `window_s`, `min_consecutive` | 0,50, 2 giây, 3 mẫu |
| Quan sát | `display_confidence`, `scene_correlation`, IoU CCTV | 0,30, 0,40, 0,30 |
| Cắt video | `pre_s`, `window_s`, `post_s` | 4, 2, 3 giây |

Các tham số huấn luyện lấy từ `train_args` và `train_results` trong `best.pt`, đối chiếu với [kết quả theo epoch](https://drive.google.com/file/d/1VfKfDQCON4iahA7LIjG5KjadBVEymvJX/view?usp=drivesdk). Các tham số suy luận lấy từ [cấu hình hiện hành](../config.yaml). Mục tiêu cấu hình là 100 epoch. Lịch sử lưu trong checkpoint và CSV có **63 epoch**, với thời gian tích lũy 6.594,86 giây. Người huấn luyện cho biết kết quả đã tương đối ổn định ở epoch 63. Mục 5.1 đối chiếu nhận xét này với từng chỉ số.

Khi tinh chỉnh quy tắc video, giữ nguyên trọng số và các mẫu đầu vào. Thay riêng số mẫu liên tiếp hoặc ngưỡng confidence rồi đếm lại số chuỗi phát cảnh báo. Mức 0,50 và 3 mẫu là quy tắc vận hành đã chọn cho dự án. Cần nhãn độc lập để lựa chọn ngưỡng tối ưu theo chi phí bỏ sót và báo sai.

### 4.3. Độ đo

**Trên ảnh.** Với các hộp được ghép đúng lớp theo ngưỡng IoU, $TP$ là dự đoán đúng, $FP$ là dự đoán không khớp và $FN$ là đối tượng bị bỏ sót.

$$
P=\frac{TP}{TP+FP},\qquad R=\frac{TP}{TP+FN},\qquad
F_1=\frac{2PR}{P+R}.
$$

AP tổng hợp đường precision–recall. mAP50 là trung bình AP theo lớp ở IoU 0,50. mAP50–95 lấy trung bình thêm trên 10 ngưỡng IoU từ 0,50 đến 0,95, bước 0,05. [Định nghĩa chỉ số phát hiện của Ultralytics](https://docs.ultralytics.com/guides/yolo-performance-metrics/). Ngưỡng IoU này phục vụ đánh giá hộp, còn confidence 0,50 quyết định một mẫu có được tính vào chuỗi.

**Trên video.** Với mốc đã kiểm chứng $t_j$ và các khoảng clip tổng hợp $[a_k,b_k)$, chương trình tính

- **Tỷ lệ bao phủ** bằng số mốc thuộc ít nhất một clip chia tổng số mốc xác minh. Một mốc nằm trong hai clip chồng nhau chỉ được tính một lần.
- **Báo giả/giờ** bằng số clip đã duyệt `sai` chia tổng số giờ nguồn đã duyệt đủ. Video không có clip cần có nhãn để được tính.
- **Độ trễ theo nội dung** bằng giây báo gần mốc thật nhất trong clip đang xét trừ giây xảy ra sự kiện. Giá trị âm nghĩa là báo trước mốc.
- **Thời gian suy luận** là thời gian đồng hồ đo cho một lô ảnh. Độ trễ này khác với chênh lệch thời gian tính trên trục video.

Với yêu cầu 3 mẫu liên tiếp, khoảng cách từ mẫu đạt đầu tiên đến mẫu thứ ba xấp xỉ $2/r$ giây, tức 0,67 giây ở 30 FPS hoặc 1 giây ở 25 FPS. Đây là thời gian tích lũy bằng chứng khi cả ba mẫu đều đạt. Quy trình xử lý tệp còn cần thời gian đọc, suy luận và xuất video.

## 5. Kết quả và phân tích

### 5.1. Kết quả mô hình trên ảnh

**Kết quả Test trên Roboflow.** Ảnh chụp mục *Metrics → Test Set* cho thấy tùy chọn *Industry Standard* đang bật. Tập Test có 633 ảnh theo bảng chia dữ liệu ở mục 2.1.

| Nguồn | Precision | Recall | F1 | mAP@50 | mAP@50–95 |
|---|---:|---:|---:|---:|---:|
| Roboflow · Test | 98,1% | 98,4% | **98,2%** | **98,6%** | Không hiển thị |

Các giá trị được chép theo độ chính xác hiển thị trên giao diện. Ảnh không tách kết quả riêng cho lớp `Accident`. Recall 98,4% trên ảnh chưa cho biết bao nhiêu vụ tai nạn trong 44 video được phát hiện.

**Kết quả Validation của YOLOv8s.** Bảng dưới trích từ lịch sử huấn luyện đi kèm `best.pt` và tệp `results.csv` của dự án.

| Tập và mốc | Precision | Recall | mAP@50 | mAP@50–95 |
|---|---:|---:|---:|---:|
| Validation, epoch 1 | 50,598% | 56,087% | 46,959% | 25,932% |
| Validation, epoch 30 | 97,088% | 96,315% | 98,056% | 90,486% |
| **Validation, epoch 63** | **97,455%** | **97,433%** | **98,859%** | **95,779%** |

Epoch 63 có mAP@50–95 cao nhất trong 63 dòng đã lưu, tăng 5,293 điểm phần trăm so với epoch 30. Để xem mức độ ổn định ở cuối lượt huấn luyện, có thể so sánh bốn epoch cuối.

| Epoch | mAP@50 trên Validation | mAP@50–95 trên Validation |
|---:|---:|---:|
| 60 | 98,893% | 95,251% |
| 61 | 98,349% | 95,342% |
| 62 | 98,513% | 95,306% |
| 63 | 98,859% | 95,779% |

So với epoch 60, mAP@50 ở epoch 63 chỉ giảm **0,034 điểm phần trăm**, dù có dao động ở hai epoch giữa. Trong cùng khoảng, mAP@50–95 tăng **0,528 điểm phần trăm**. Nhận xét kết quả gần như đi ngang phù hợp nhất với mAP@50 khi so hai mốc này.

**Giới hạn so sánh.** Ảnh Test không hiển thị tên mô hình hoặc mã checkpoint. Việc các chỉ số ổn định ở cuối quá trình huấn luyện chưa đủ để xác nhận Roboflow đã đánh giá đúng tệp `best.pt` đang dùng. Chưa có hai kết quả trên cùng tập Test để xếp hạng mô hình. Mục 5.3 so sánh các quy tắc cảnh báo trên cùng 44 video.

### 5.2. Diễn biến quá trình huấn luyện

**YOLOv8s của dự án**

Hai biểu đồ trích 13 mốc cách nhau 5 epoch từ [`results.csv`](https://drive.google.com/file/d/1VfKfDQCON4iahA7LIjG5KjadBVEymvJX/view?usp=drivesdk), bắt đầu ở epoch 3 và kết thúc ở epoch 63. Bảng số liệu đi kèm dùng được cả khi trình xem Markdown không hỗ trợ Mermaid.

```mermaid
xychart-beta
    title "mAP50–95 trên Validation"
    x-axis "Epoch" [3, 8, 13, 18, 23, 28, 33, 38, 43, 48, 53, 58, 63]
    y-axis "mAP50–95 (%)" 0 --> 100
    line [43.751, 74.681, 84.080, 86.288, 88.529, 90.047, 91.078, 92.552, 93.102, 93.473, 94.193, 95.014, 95.779]
```

```mermaid
xychart-beta
    title "Sai số định vị hộp trên tập huấn luyện"
    x-axis "Epoch" [3, 8, 13, 18, 23, 28, 33, 38, 43, 48, 53, 58, 63]
    y-axis "Box loss" 0 --> 1.5
    line [1.24331, 0.98438, 0.87455, 0.78302, 0.72146, 0.69450, 0.64345, 0.62570, 0.57411, 0.55695, 0.52773, 0.49936, 0.48120]
```

| Epoch | Box loss Train | Box loss Val | Class loss Train | Class loss Val | DFL Train | DFL Val | mAP50–95 Val |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1,06154 | 1,61413 | 1,50330 | 1,80028 | 1,43027 | 2,08049 | 25,932% |
| 10 | 0,92062 | 0,84786 | 0,93368 | 0,86256 | 1,30599 | 1,29789 | 79,680% |
| 20 | 0,76760 | 0,68130 | 0,70075 | 0,52047 | 1,19787 | 1,12460 | 86,858% |
| 30 | 0,67472 | 0,56001 | 0,57299 | 0,38212 | 1,13248 | 1,02141 | 90,486% |
| 40 | 0,59690 | 0,49636 | 0,49178 | 0,33139 | 1,08440 | 0,97887 | 92,797% |
| 50 | 0,55275 | 0,43258 | 0,44446 | 0,29070 | 1,05706 | 0,92395 | 93,947% |
| 60 | 0,49886 | 0,38284 | 0,39242 | 0,25366 | 1,02882 | 0,89486 | 95,251% |
| 63 | 0,48120 | 0,35543 | 0,37928 | 0,24104 | 1,01343 | 0,87032 | 95,779% |

Từ epoch 30 đến 63, box loss trên Validation giảm từ 0,56001 xuống 0,35543. Trong cùng khoảng, mAP@50 tăng 0,803 điểm phần trăm, chậm hơn mức tăng của mAP@50–95. Xu hướng này phù hợp với việc hộp được định vị sát hơn khi đánh giá ở ngưỡng IoU cao.

**Biểu đồ trên Roboflow.** Hai ảnh chụp cho thấy các xu hướng sau. Mốc cuối của trục *Model Performance* là 96, trong khi `results.csv` lưu 63 epoch. Vì vậy, hai biểu đồ Mermaid phía trên chỉ dùng số liệu từ CSV.

| Biểu đồ | Quan sát từ ảnh |
|---|---|
| Model Performance | Đường mAP tăng nhanh trong những epoch đầu rồi dao động quanh 99%. Đường mAP@50:95 tăng từ khoảng 88% lên hơn 98% ở cuối biểu đồ. Cả hai cùng giảm quanh epoch 83 rồi phục hồi. |
| Loss | Cả ba đường Box Location Loss, Class Loss và Box Overlap Loss đều giảm. Mức giảm rõ nhất ở đầu quá trình và sau khoảng epoch 87. |

Các giá trị đọc từ đường biểu diễn chỉ mang tính xấp xỉ. Bảng Test ở mục 5.1 dùng trực tiếp số trên thẻ *Metrics*. Các tên loss trên Roboflow được giữ nguyên vì ảnh không cung cấp công thức để đối chiếu với CIoU, BCE và DFL của YOLOv8s.

### 5.3. So sánh các quy tắc trên cùng 44 video

Để đo riêng ảnh hưởng của điều kiện liên tiếp, phát lại **7.775 điểm confidence** từ CSV theo thời gian gốc, giữ cùng logic cửa sổ, ROI và ngưỡng 0,50. Mô hình cơ sở dùng cùng YOLOv8s nhưng chỉ cần một mẫu để bắt đầu cảnh báo. Mỗi chuỗi liên tục chỉ đếm một lần.

| Mẫu liên tiếp | Video có báo / 44 | Lần báo CCTV | Lần báo dashcam | Tổng lần báo | Giảm so với cơ sở |
|---:|---:|---:|---:|---:|---:|
| 1 · cơ sở | 37 | 353 | 114 | 467 | — |
| 2 | 30 | 187 | 72 | 259 | 44,54% |
| **3 · hiện tại** | **27** | **120** | **40** | **160** | **65,74%** |
| 4 | 26 | 80 | 29 | 109 | 76,66% |

Ở điều kiện 3 mẫu, thay ngưỡng từ 0,45 sang 0,50 rồi 0,55 cho kết quả lần lượt **180, 160 và 146** lần báo. Khi tăng lên 0,60 còn 118 lần. Cảnh báo ít hơn có thể giúp giảm khối lượng duyệt, đồng thời che mất một số tình huống có thật.

### 5.4. Kết quả xuất video

| Nhóm | Video có báo | Cặp MP4 | Bản tổng hợp bị ngắn | Số lần báo/giờ nguồn |
|---|---:|---:|---:|---:|
| CCTV | 21/35 | 120 | 12 | 169,73 |
| Dashcam | 6/9 | 40 | 2 | 170,55 |
| **Tổng** | **27/44** | **160** | **14** | **169,93** |

Đã kiểm tra 320 MP4, 44 biểu đồ, 88 CSV theo nguồn và 2 CSV chung. Có 146 bản tổng hợp đủ 9 giây và 14 bản ngắn hơn do giới hạn đầu hoặc cuối nguồn. Các khoảng đã cắt có thể chồng nhau. Nếu mở lần lượt toàn bộ clip, người duyệt sẽ thấy một số cảnh lặp lại.

**Cách đọc một cảnh báo.** Trong `5.mp4`, ba mẫu tại giây 10,000, 10,333 và 10,667 đạt lần lượt 54,14%, 66,91% và 73,25%. Hệ thống báo ở mẫu thứ ba. Cửa sổ ngắn từ 8,700 đến 10,700 giây nằm trong đoạn tổng hợp từ 4,700 đến 13,700 giây. Xem [biểu đồ CCTV](../ket_qua/5/5_mp4.png), [bảng Accident](../ket_qua/5/5_mp4.csv) và [bảng Tracking](../ket_qua/5/5_mp4_tracking.csv).

### 5.5. Thời gian suy luận trên máy hiện tại

Đo bằng đồng hồ đơn điệu với CUDA đồng bộ trước và sau mỗi lần gọi. Dùng 8 mẫu đầu của mỗi nguồn, làm nóng 5 lần rồi lặp lại cùng lô 30 lần, suy luận FP32 trên GPU. Phép đo gồm tiền xử lý của bộ dự đoán, suy luận, hậu xử lý và chuyển kết quả về CPU. Ảnh được giải mã sẵn. Không tính thời gian mở video, tính optical flow, nạp mô hình, vẽ PNG hoặc mã hóa MP4.

| Nguồn | Kích thước gốc (rộng × cao) | Trung vị/lô | P95/lô | Thông lượng trung bình |
|---|---:|---:|---:|---:|
| CCTV · `5.mp4` | 572 × 604 | 47,99 ms | 53,69 ms | 163,37 ảnh/giây |
| Dashcam · `1.mp4` | 1.222 × 720 | 30,28 ms | 32,15 ms | 262,21 ảnh/giây |

Hai nguồn có tỷ lệ khung hình khác nhau. Chỉ với hai lô lặp lại, chưa thể suy rộng thông lượng cho mọi camera hay khẳng định hệ thống đáp ứng thời gian thực.

### 5.6. Phân tích lỗi và trường hợp cần duyệt

Trong 17 video không báo, **7 video** không có mẫu đạt 50%, **7 video** có chuỗi dài nhất bằng 1 và **3 video** có chuỗi dài nhất bằng 2. Phân nhóm này cho biết nên kiểm tra bộ phát hiện hay quy tắc liên tiếp trước.

| Trường hợp | Dữ liệu quan sát | Phân tích và kiểm tra tiếp |
|---|---|---|
| `7.mp4` · xe máy và xe tải | Không có hộp đạt mức hiển thị 0,30 ở 44 mẫu của lượt hiện tại. | Giảm số mẫu liên tiếp không giúp nếu đầu vào không có hộp. Thử nghiệm trước ở kích thước 960 từng cho hộp quanh giây 7,8. Cần lặp lại ở cùng lịch lấy mẫu. |
| `p8-izV9WSjU.mp4` · hình 300 × 240 | Có 8 mẫu đạt 50%, đỉnh 64,06%, chuỗi dài nhất 2. | Quy tắc 3 mẫu chặn toàn bộ chuỗi. Cần xem vùng bị che và thử tăng tần suất quanh giây 26. |
| `1.mp4` · dashcam | Mốc tham khảo 8,2 giây nằm ngoài hai đoạn tổng hợp. Hệ thống báo ở 23,000 và 24,667 giây. | Một video có báo vẫn có thể bỏ qua thời điểm cần xem. Cần xác minh mốc 8,2 giây và duyệt riêng hai lần báo về cuối. |
| `8.mp4` · trong cửa hàng | 8 mẫu đạt ngưỡng, tối đa 2 mẫu liên tiếp. Quy tắc một mẫu tạo 6 lần báo, quy tắc ba mẫu không báo. | Ví dụ cho thấy bộ lọc thời gian có thể loại phản ứng ngắn ngoài phạm vi giao thông. |
| `G.mp4` · dashcam | 20 lần báo trong khoảng 5 phút, chiếm một nửa số cảnh báo dashcam. | Cần phân biệt nhiều vụ riêng với một tình huống bị ngắt chuỗi nhiều lần. Chưa thể gắn nhãn sai cho cả 20 lần. |

Chưa có mốc xác minh ở cột `giay_tai_nan` và chưa có clip được đánh dấu `dung` hoặc `sai` trong lượt này. Do đó chưa tính ma trận nhầm lẫn theo sự kiện, recall video, F1 video hay báo giả/giờ. [Bảng mốc đối chiếu](../ket_qua/moc_kiem_tra.csv) và [bảng kết luận](../ket_qua/tong_hop.csv) cho phép bổ sung các phép đo sau khi duyệt.

## 6. Hạn chế và hướng phát triển

| Ưu tiên | Hạn chế | Thử nghiệm đề xuất | Cách quyết định |
|---|---|---|---|
| 1 | Thiếu nhãn sự kiện và tính độc lập của dữ liệu chưa được xác nhận | Đánh dấu từng vụ, thời điểm, đoạn không tai nạn và cảnh phát lại. Kiểm tra các ảnh có tên gốc và dung lượng trùng nhau. Chia tập theo video nguồn hoặc camera. | Chốt một tập Test riêng, không dùng để chỉnh ngưỡng. Báo cáo kết quả riêng theo camera. |
| 2 | Lấy phần nguyên làm tốc độ thay đổi đột ngột giữa 29,97 và 30 FPS | So sánh quy tắc hiện tại với lấy mẫu đều theo thời gian và tăng tần suất gần vùng nghi vấn. Với nguồn dưới 20 FPS, mặc định không đủ 3 mẫu trong 2 giây. | So mức bao phủ, báo giả/giờ và số khung thực sự phải suy luận. |
| 3 | Vật thể nhỏ, bị che hoặc va chạm ngắn | Thử đầu vào 640 và 960 trên cùng thời điểm, giữ nguyên trọng số và ngưỡng. Bổ sung ảnh có xe máy nhỏ, góc xa và vật che khuất. | Xem recall theo kích cỡ hộp, thay đổi thời gian xử lý và VRAM. |
| 4 | Ba mẫu có thể thuộc ba vùng khác nhau. Đổi cảnh chỉ khởi động lại tín hiệu theo dõi. | Thử ngắt chuỗi khi đổi cảnh và thử yêu cầu nhất quán không gian riêng cho CCTV. Giữ nguyên bộ quy tắc gốc làm đối chứng. | Kiểm tra số lần báo tại chuyển cảnh và số sự kiện xe chuyển động nhanh bị mất. |
| 5 | Nhiều clip chồng nhau và độ trễ toàn quy trình chưa đo | Giữ từng cặp video theo yêu cầu, thêm nhóm sự kiện khi đánh giá. Đo riêng đọc tệp, suy luận, vẽ biểu đồ và mã hóa. | Đo số clip trên mỗi vụ, số phút người duyệt phải xem và P95 thời gian hoàn thành mỗi video. |

**Thứ tự thực hiện.** Ưu tiên xác minh nhãn và nguồn dữ liệu trước. Sau đó so sánh quy tắc một mẫu, ba mẫu và biến thể lấy mẫu dày trên cùng tập đã khóa. Khi đo precision, recall và F1 theo vụ, cần quy định dung sai thời gian và ghép một cảnh báo với tối đa một vụ. Quy tắc bao phủ hiện tại chỉ trả lời liệu người duyệt có nhìn thấy mốc thật trong ít nhất một clip hay không.

## 7. Tài liệu tham khảo và phụ lục

### 7.1. Tài liệu kỹ thuật và bài báo

1. Ultralytics. [YOLOv8 Models, Benchmarks and Usage Examples](https://docs.ultralytics.com/models/yolov8/). Kiến trúc và tác vụ phát hiện.
2. Ultralytics. [Predictor](https://docs.ultralytics.com/reference/engine/predictor/) và [Loss](https://docs.ultralytics.com/reference/utils/loss/). Tiền xử lý, CIoU, phân loại và DFL.
3. Ultralytics. [YOLO Performance Metrics](https://docs.ultralytics.com/guides/yolo-performance-metrics/). Cách hiểu precision, recall và mAP.
4. Loshchilov, I. và Hutter, F. (2019). [Decoupled Weight Decay Regularization](https://arxiv.org/abs/1711.05101). ICLR.
5. Li, X. và cộng sự (2020). [Generalized Focal Loss: Learning Qualified and Distributed Bounding Boxes for Dense Object Detection](https://arxiv.org/abs/2006.04388). NeurIPS.
6. OpenCV. [Optical Flow](https://docs.opencv.org/4.x/d4/dee/tutorial_optical_flow.html). Theo dõi điểm bằng Lucas–Kanade.

### 7.2. Mã nguồn và dữ liệu dự án

- [Kho mã GitHub](https://github.com/chiendoan77/accident_camera) và [cấu hình tại máy](../config.yaml). Số liệu này dùng phiên bản trong thư mục làm việc, gồm các thay đổi chưa có trong commit `1c5fb52`.
- [Bản dữ liệu YOLOv8](https://drive.google.com/drive/folders/11P9CvlAu_9byiibHs9FE4BsT1Mas3_k1), [thư mục huấn luyện v7](https://drive.google.com/drive/folders/1fz3cETsDrHAHGi5I1RGHvR8dQIhXcauY) và [bảng 63 epoch](https://drive.google.com/file/d/1VfKfDQCON4iahA7LIjG5KjadBVEymvJX/view?usp=drivesdk). Các liên kết Drive có thể yêu cầu quyền đọc.
- [Quy trình vận hành](quy_trinh.md), [thuật toán](thuat_toan.md) và [lịch sử thử nghiệm](tinh_chinh.md). Các đợt trước sử dụng lịch lấy mẫu và tiêu chí khác. So sánh ở mục 5.3 chỉ dùng dữ liệu của lượt hiện tại.

### 7.3. Ảnh chụp Roboflow do người thực hiện cung cấp

| Tên tệp gốc | Nội dung đối chiếu | Mục sử dụng |
|---|---|---|
| `Screenshot 2026-12-31 224917.png` | Chỉ số Test khi bật Industry Standard | 5.1 |
| `Screenshot 2026-12-31 225021.png` | Số ảnh và tỷ lệ chia ba tập | 2.1 |
| `Screenshot 2026-12-31 225117.png` | Diễn biến mAP và mAP@50:95 | 5.2 |
| `Screenshot 2026-12-31 225137.png` | Diễn biến ba thành phần loss | 5.2 |

### 7.4. Kiểm tra độc lập `best.pt` trên ảnh Test

Đây là phép đo đề xuất để bổ sung kết quả Test cho đúng checkpoint đang triển khai. Khi có bản xuất cục bộ, kiểm tra khóa `test` trong `data.yaml` trỏ tới 633 ảnh và thứ tự lớp là `0 = Accident`, `1 = No Accident`. Với bản xuất đặt tại `roboflow_v7/yolov8`, chạy từ thư mục gốc dự án bằng PowerShell.

```powershell
.venv\Scripts\yolo.exe detect val model=best.pt data=roboflow_v7/yolov8/data.yaml split=test imgsz=640 batch=8 plots=True
```

Ghi lại kết quả chung và kết quả riêng của lớp `Accident`, kèm ma trận nhầm lẫn. Khi có trọng số đối chứng, lặp lại lệnh với cùng dữ liệu và tham số, chỉ thay `model`. Giữ tập Test tách khỏi quá trình chọn ngưỡng.

### 7.5. Tái lập kết quả trên video

Chạy từ thư mục gốc với môi trường đã cài các thư viện trong `requirements.txt`, có `best.pt` và hai thư mục video đầu vào. Dùng thư mục kết quả riêng để tránh ghi đè dữ liệu đã duyệt.

```powershell
py main.py --out ket_qua_tai_lap
py main.py --evaluate --out ket_qua_tai_lap
.venv\Scripts\python -m unittest discover -s tests
```

Sau khi chạy dòng đầu, điền mốc thật và kết quả duyệt trước khi dùng `--evaluate`. Ghi `-` cho video đã kiểm tra và chắc chắn không có tai nạn. Ô trống có nghĩa là chưa xác minh. Ở lần kiểm tra báo cáo, **21/21 kiểm thử phần mềm đạt**. Các kiểm thử xác nhận hành vi của chương trình và định dạng đầu ra.

Để lặp lại bảng đối chứng, đọc CSV chính của từng video theo thứ tự `time_s`. Dùng cùng FPS gốc, đặt lại trạng thái `Accident2s` ở đầu mỗi video và truyền lần lượt các giá trị `accident_conf` vào bộ đếm. Chạy bốn lượt với `min_consecutive` lần lượt bằng 1, 2, 3, 4 và giữ `confidence=0.50`. Đếm số lần bắt đầu chuỗi. Lượt 3 mẫu phải tái hiện số lần báo của từng video trong bảng tổng hợp.

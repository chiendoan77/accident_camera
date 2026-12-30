# Quy trình phân tích video giao thông

[Thuật toán xử lý](thuat_toan.md) · [Quá trình tinh chỉnh](tinh_chinh.md) · [Danh mục tệp](mo_ta.txt)

Mỗi video đầu vào có một thư mục kết quả riêng. Hệ thống tìm **một đoạn đáng xem nhất** trong video, kèm bằng chứng để người xem kiểm tra. Một video có thể có nhiều cửa sổ WIN nhưng chỉ xuất một clip tổng hợp.

## Chạy từ thư mục gốc

Đặt video vào `thuat_toan/video_input/` hoặc truyền đường dẫn trực tiếp. Các đường dẫn trong [cấu hình](../config.yaml) được tính từ thư mục chứa `main.py`. Nếu chưa cài thư viện, chạy `py -m pip install -r requirements.txt` trong môi trường Python của dự án. Kiểm tra ba mô hình tại các đường dẫn `winloss.model`, `frame.presenter_model` và `tracker.detector_model`.

| Mục đích | Lệnh trên Windows |
|---|---|
| Thử một video và giữ kết quả trên máy | `py main.py --no-upload 7.mp4` |
| Phân tích một tệp ngoài thư mục đầu vào | `py main.py "D:\Video giao thông\camera 01.mp4"` |
| Phân tích hai video đã chọn | `py main.py 1.mp4 7.mp4` |
| Xử lý toàn bộ thư mục đầu vào | `py main.py` |
| Đăng nhập Google lần đầu hoặc cấp lại quyền | `py main.py --drive-login` |
| Tải lại kết quả đã ghép của hai thư mục | `py main.py --upload-only 7 A` |
| Tải lại mọi bộ kết quả đã ghép | `py main.py --upload-only` |

**Lưu ý trước khi chạy.** Cấu hình hiện bật tải tự động lên thư mục Drive dùng chung. Dùng `--no-upload` cho một lần chạy hoặc đặt `drive.enabled` thành `false` để tắt mặc định. Khi phân tích lại, chương trình dọn các tệp đầu ra đã cấu hình của video đó. Hãy sao lưu trước nếu cần so sánh hai lần chạy.

## Từ video gốc đến kết quả

1. **Chuẩn hóa video.** Kiểm tra khả năng đọc và FPS. Video thấp hơn 720 px được phóng và làm nét. Video từ 720 px trở lên được dùng trực tiếp.
2. **Tách cảnh và loại đoạn có người dẫn.** So sánh màu giữa các khung liên tiếp bằng hai kênh H và S. Đánh dấu khoảng có khuôn mặt lớn kéo dài. Bước này chạy trước khi tính điểm để các đoạn bị loại không góp phiếu.
3. **Tìm sự kiện trong từng cảnh.** Trượt cửa sổ 2 giây, bước 0,25 giây. Kết hợp phiếu mô hình, thay đổi hình ảnh và kiểm tra giao thông. Lưu điểm cùng nhãn của từng cửa sổ.
4. **Quyết định có thử lại hay không.** Sau khi xử lý hết lượt đầu, lấy số video có WIN chia cho tổng số video đã chọn, kể cả video lỗi. Nếu tỷ lệ dưới 80%, chỉ thử lại các video LOSS xử lý được, lần này thêm kênh V. Giữ nguyên WIN lượt đầu. Nếu lượt bổ sung lỗi, giữ kết quả cũ kèm cảnh báo.
5. **Chọn đoạn để xem.** Với WIN, chọn cửa sổ điểm cao nhất, phân loại camera, phân tích ngược trước sự kiện rồi cắt clip tổng hợp. Với LOSS, bỏ qua phân loại, theo dõi và cắt tổng hợp. Nếu có cửa sổ hợp lệ, vẫn xuất đoạn 2 giây điểm cao nhất để đối chiếu.
6. **Xuất báo cáo và tải lên.** Ghi CSV, biểu đồ và kết luận vào `out_put/<tên_video>/`. Sau khi xuất thành công, chương trình tải bộ kết quả WIN nếu đang bật Drive. Lỗi xử lý một video hoặc lỗi tải lên được ghi nhận riêng để các video khác tiếp tục chạy.

> Tỷ lệ 80% phụ thuộc vào nhóm video được chọn. Một video LOSS chạy riêng sẽ được thử thêm V. Cùng video đó có thể chỉ chạy H và S khi nằm trong một nhóm có nhiều WIN.

## Đọc kết quả qua ví dụ video 7

Mở `out_put/7/ket_luan.txt` trước. Trong lượt kiểm tra ngày 26/12/2026, cửa sổ được chọn bắt đầu tại **t = 6,500 giây**. Mốc này là đầu cửa sổ trên video gốc. Xe máy và xe tải tiến sát nhau vào khoảng giây 7,6.

| Phần của clip | Thời gian trên video gốc | Thời gian trong clip |
|---|---|---|
| Trước sự kiện | 2,5–6,5 giây | 0–4 giây |
| Cửa sổ WIN | 6,5–8,5 giây | 4–6 giây |
| Sau sự kiện | 8,5–11,5 giây | 6–9 giây |

Clip giữ thứ tự thời gian gốc và âm thanh nếu có. Chỉ bước theo dõi xử lý khung hình theo chiều ngược. Độ dài mục tiêu bằng `lookback_s + winloss.window_s + after_s`, hiện là **4 + 2 + 3 = 9 giây**. Nếu chạm đầu, cuối nguồn hoặc khoảng bị loại, clip ngắn hơn và kết luận ghi phần thiếu. Nếu đổi thời lượng, cần chỉnh cả tên `files.clip` nếu muốn tên phản ánh độ dài mới.

| Kết quả | Cách kiểm tra |
|---|---|
| WIN | Xem `tong_hop_9s.mp4` để hiểu diễn biến và `winloss_2s.mp4` để kiểm tra cửa sổ đã chọn. |
| LOSS | Đọc lý do trong kết luận. Nếu không có cảnh hợp lệ đủ dài, sẽ không có đoạn 2 giây. |
| Camera `unknown` | Vẫn có clip tổng hợp khi WIN. Chương trình bỏ qua biểu đồ theo dõi vì chưa đủ căn cứ chọn phương pháp. |
| Lỗi xử lý | Xem kết luận của video và mục `error` trong [nhật ký chạy](tinh_chinh.log). |

Trên biểu đồ WIN/LOSS, trục thời gian biểu thị **đầu cửa sổ**. Để kiểm tra từng khung, tra `time_s` trong `du_lieu.csv`. Xem [cách tính và đơn vị đo](thuat_toan.md) trước khi diễn giải điểm và tốc độ.

## Kiểm tra Google Drive

Đích hiện tại là [MODEL_v1/accident](https://drive.google.com/drive/folders/16w6yDwEDq1yYrxgu3UcTc3d9c5DZsPDD). Mỗi thư mục con mang tên bộ kết quả trên máy và chứa CSV, ảnh WIN/LOSS, ảnh Optical Flow hoặc ByteTrack nếu có và clip tổng hợp. Video gốc, đoạn đối chiếu 2 giây và kết luận chỉ lưu trên máy.

- Khi đăng nhập, chọn tài khoản có quyền ghi vào thư mục đích. Quyền OAuth được cấu hình cho phép quản lý Drive. Giữ kín tệp thông tin ứng dụng và token.
- Chương trình so sánh nội dung bằng MD5, bỏ qua tệp giống hệt và chỉ cập nhật tệp khác nội dung có dấu nhận diện của ứng dụng. Nếu gặp tệp trùng tên của người khác, chương trình báo lỗi và giữ nguyên tệp đó.
- Khi mạng gián đoạn, xem `docs/drive.log` trên máy rồi chạy `py main.py --upload-only 7` cho thư mục cần thử lại. Lệnh này dùng tên thư mục kết quả, không cần phân tích lại video.

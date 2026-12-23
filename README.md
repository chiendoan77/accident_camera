# accident_camera

Phát hiện tai nạn từ video CCTV và dashcam.

## Cài đặt

    pip install -r requirements.txt

## Chuẩn bị

Repo không kèm model và video. Cần tự thêm:

- `best.pt` ở thư mục gốc (class 0 = accident, 1 = no accident)
- video (`.mp4`, `.avi`, `.mov`, `.mkv`) trong thư mục `video_inputt/`

## Chạy

    python main.py
    python main.py video_inputt/v1.mp4 --model best.pt --out runs/main

## Cấu hình

Mọi đường dẫn và ngưỡng nằm trong `config.yaml`.

## Kết quả

    runs/main/
      summary.csv          # tổng hợp các video
      v1/
        ket_luan.txt       # kết luận của video
        windows.csv        # kết quả từng cửa sổ 3 giây
        ket_luan.txt       # kết luận 2 bước
        chart.png
        result.mp4
        alarms/            # ảnh + clip, chỉ có khi xác nhận tai nạn
      v2/
        ...

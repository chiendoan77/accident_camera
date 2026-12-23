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

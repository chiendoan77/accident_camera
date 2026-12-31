# accident_camera

Phát hiện tai nạn trong video CCTV và camera hành trình bằng YOLO. Đặt `best.pt` ở thư mục gốc và chia video vào `thuat_toan/video_input/cctv` hoặc `thuat_toan/video_input/dash`.

## Chạy trên Windows

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
py main.py
```

Để chạy riêng một video và giữ kết quả của lần chạy trước, dùng thư mục đích riêng.

```powershell
py main.py "D:\Camera\hanhtrinh.mp4" --cam dash --out ket_qua_thu
```

Xem [quy trình](docs/quy_trinh.md), [thuật toán](docs/thuat_toan.md), [tinh chỉnh](docs/tinh_chinh.md) và [mô tả các tệp](docs/mo_ta.txt).

"""Chạy toàn bộ: win_loss -> cctvORdash -> cctv / dashcam.

    python main.py                              # mọi video trong video_inputt
    python main.py video_inputt/v1.mp4          # một hoặc nhiều video
    python main.py --model best.pt --out runs/main
    python main.py --upload                     # đẩy video có tai nạn lên Google Drive
    python main.py --drive                      # đọc video từ thư mục Drive mặc định
    python main.py --drive ID_THU_MUC --upload  # thư mục khác, rồi upload video tai nạn
"""
import argparse
import csv
from pathlib import Path

from thuattoan.alarm.alarm import FREEZE_S, Alarm
from thuattoan.report import report
from thuattoan.win_loss import win_loss

ROOT = Path(__file__).resolve().parent
VIDEO_EXT = {".mp4", ".avi", ".mov", ".mkv"}


def find_videos(paths):
    """Nhận file hoặc thư mục, trả về danh sách video."""
    videos = []
    for p in map(Path, paths):
        if p.is_dir():
            videos += sorted(f for f in p.iterdir() if f.suffix.lower() in VIDEO_EXT)
        else:
            videos.append(p)
    return videos


def process(video, model, out_dir, make_video, upload, service=None):
    """Xử lý 1 video đã có trên máy. Trả về dòng tổng hợp."""
    alarm = Alarm(video, out_dir / "alarms")
    rows = win_loss.run(video, model, alarm)
    win_loss.save_csv(out_dir / f"{video.stem}.csv", rows)
    times = [round(r["time"], 2) for r in alarm.records]
    report.save_chart(out_dir / f"{video.stem}_chart.png", rows, video.name, times, FREEZE_S)
    if make_video:
        report.save_video(out_dir / f"{video.stem}_result.mp4", video, rows)
    hits = alarm.records
    error = ""
    if upload and hits:
        from thuattoan.google_drive.drive_upload import upload_accidents

        if upload_accidents([video], service).get(video.name) is None:
            error = "upload thất bại"
    return {
        "video": video.name,
        "accident_windows": sum(r["result"] == "accident" for r in rows),
        "confirmed": bool(hits),
        "times_s": " ".join(str(t) for t in times),
        "error": error,
    }


def local_jobs(videos):
    for video in videos:
        yield video.name, lambda video=video: video, False


def drive_jobs(service, folder_id):
    """Sinh (tên, hàm tải về, là_file_tạm) cho từng video trên Drive."""
    from thuattoan.google_drive import drive_upload as drive

    files = drive.list_videos(service, folder_id)
    print(f"Tìm thấy {len(files)} video trên Google Drive.")
    used = set()
    for f in files:
        name = drive.safe_name(f["name"])
        stem, ext = Path(name).stem, Path(name).suffix or ".mp4"
        if stem.lower() in used:                    # trùng tên: thêm ID để không ghi đè kết quả
            stem = f"{stem}_{f['id'][:6]}"
        used.add(stem.lower())
        dest = ROOT / "_tmp_video" / f["id"] / f"{stem}{ext}"
        yield stem + ext, lambda i=f["id"], d=dest: drive.download_video(service, i, d), True


def run_all(jobs, model, out_dir, make_video=True, upload=False, service=None):
    """Chạy lần lượt từng video; lỗi ở một video không làm dừng cả lượt."""
    out_dir = Path(out_dir)
    summary = []
    for name, fetch, temporary in jobs:
        print(f"\n===== {name} =====")
        video = None
        try:
            video = fetch()
            summary.append(process(video, model, out_dir, make_video, upload, service))
        except Exception as e:
            print(f"LỖI: {e}")
            summary.append({"video": name, "accident_windows": "", "confirmed": "",
                            "times_s": "", "error": str(e)})
        finally:
            if temporary:                           # xoá bản tải tạm, kể cả khi lỗi
                tmp = ROOT / "_tmp_video"
                for f in tmp.glob(f"*/{name}"):
                    f.unlink()
                    f.parent.rmdir()
        win_loss.save_csv(out_dir / "summary.csv", summary)   # lưu sau mỗi video
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("videos", nargs="*", help="file/thư mục trên máy (mặc định: video_inputt)")
    ap.add_argument("--drive", nargs="?", const="", metavar="ID_THU_MUC", help="đọc video từ Google Drive")
    ap.add_argument("--model", default=str(ROOT / "best.pt"), help="model accident / no accident")
    ap.add_argument("--out", default=ROOT / "runs" / "main")
    ap.add_argument("--upload", action="store_true", help="upload video có tai nạn lên Drive")
    ap.add_argument("--no-video", action="store_true", help="không xuất video MP4")
    a = ap.parse_args()

    if a.drive is not None and a.videos:
        raise SystemExit("Chọn một trong hai: video trên máy hoặc --drive.")
    if not Path(a.model).is_file():
        raise SystemExit(f"Không tìm thấy model: {a.model}")

    service = None
    if a.drive is not None or a.upload:
        from thuattoan.google_drive import drive_upload as drive

        service = drive.get_drive_service()
    if a.drive is not None:
        jobs = drive_jobs(service, a.drive or drive.SOURCE_FOLDER_ID)
    else:
        videos = find_videos(a.videos or [ROOT / "video_inputt"])
        if not videos:
            raise SystemExit("Không tìm thấy video nào.")
        jobs = local_jobs(videos)

    from ultralytics import YOLO

    model = YOLO(a.model)
    print("Lớp của model:", model.names, "(cần 0 = accident, 1 = no accident)")
    summary = run_all(jobs, model, a.out, not a.no_video, a.upload, service)

    print("\n===== TỔNG HỢP =====")
    if not summary:
        print("Không có video nào được xử lý.")
    for s in summary:
        status = f"CÓ tai nạn tại {s['times_s']}s" if s["confirmed"] is True else (
            "chưa xác nhận" if s["confirmed"] is False else "không xử lý được")
        if s["error"]:
            status += f" (LỖI: {s['error']})"
        print(f"{s['video']}: {status}")
    print(f"Kết quả (CSV, biểu đồ, MP4) lưu tại: {a.out}")


if __name__ == "__main__":
    main()
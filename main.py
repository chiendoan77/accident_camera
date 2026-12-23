"""Chạy toàn bộ: win_loss -> cctvORdash -> cctv / dashcam.

    python main.py                              # mọi video trong video_inputt
    python main.py video_inputt/v1.mp4          # một hoặc nhiều video
    python main.py --model best.pt --out runs/main
    python main.py --upload                     # đẩy video có tai nạn lên Google Drive
"""
import argparse
from pathlib import Path

from thuattoan.win_loss import win_loss

ROOT = Path(__file__).resolve().parent
VIDEO_EXT = {".mp4", ".avi", ".mov", ".mkv"}


def find_videos(paths):
    """Nhận file hoặc thư mục, trả về danh sách video."""
    videos = []
    for p in map(Path, paths):
        if p.is_dir():
            videos += sorted(f for f in p.iterdir() if f.suffix.lower() in VIDEO_EXT)
        elif p.is_file():
            videos.append(p)
        else:
            print(f"Bỏ qua, không tồn tại: {p}")
    return videos


def run_all(videos, model, out_dir):
    """Chạy từng video, lưu CSV chi tiết và một file tổng hợp. Trả về các dòng tổng hợp."""
    out_dir = Path(out_dir)
    summary, used = [], set()
    for video in videos:
        name, i = video.stem, 2
        if name.lower() in used:                   # tránh ghi đè CSV của video trùng tên
            name = f"{video.stem}_{video.suffix[1:]}"
        while name.lower() in used:
            name, i = f"{video.stem}_{i}", i + 1
        used.add(name.lower())
        print(f"\n===== {video.name} =====")
        try:
            rows = win_loss.run(video, model)
            win_loss.save_csv(out_dir / f"{name}.csv", rows)
            hits = [r for r in rows if r["confirmed"] is True]
            summary.append({
                "video": video.name,
                "accident_windows": sum(r["result"] == "accident" for r in rows),
                "confirmed": bool(hits),
                "times_s": " ".join(str(r["end_s"]) for r in hits),
                "error": "",
            })
        except Exception as e:                     # một video lỗi không làm dừng cả lượt
            print(f"LỖI: {e}")
            summary.append({"video": video.name, "accident_windows": "", "confirmed": "",
                            "times_s": "", "error": str(e)})
    win_loss.save_csv(out_dir / "summary.csv", summary)
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("videos", nargs="*", default=[ROOT / "video_inputt"])
    ap.add_argument("--model", default=str(ROOT / "best.pt"), help="model accident / no accident")
    ap.add_argument("--out", default=ROOT / "runs" / "main")
    ap.add_argument("--upload", action="store_true", help="upload video có tai nạn lên Drive")
    a = ap.parse_args()

    videos = find_videos(a.videos)
    if not videos:
        raise SystemExit("Không tìm thấy video nào.")
    if not Path(a.model).is_file():
        raise SystemExit(f"Không tìm thấy model: {a.model}")

    from ultralytics import YOLO

    model = YOLO(a.model)
    print("Lớp của model:", model.names)
    try:
        win_loss.check_classes(model.names)
    except ValueError as e:
        raise SystemExit(str(e))
    summary = run_all(videos, model, a.out)

    print("\n===== TỔNG HỢP =====")
    for s in summary:
        status = f"LỖI: {s['error']}" if s["error"] else (
            f"CÓ tai nạn tại {s['times_s']}s" if s["confirmed"] else
            f"chưa xác nhận ({s['accident_windows']} cửa sổ accident)")
        print(f"{s['video']}: {status}")
    print(f"CSV lưu tại: {a.out}")

    if a.upload:
        from thuattoan.google_drive.drive_upload import upload_accidents

        confirmed = {s["video"] for s in summary if s["confirmed"] is True}
        upload_accidents([v for v in videos if v.name in confirmed])


if __name__ == "__main__":
    main()
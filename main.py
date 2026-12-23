"""Chạy toàn bộ: win_loss -> cctvORdash -> cctv / dashcam.

    python main.py                              # mọi video trong video_inputt
    python main.py video_inputt/v1.mp4          # một hoặc nhiều video
    python main.py --model best.pt --out runs/main
    python main.py --frames-per-s 6              # số khung lấy mỗi giây
    python main.py --upload                     # đẩy video có tai nạn lên Google Drive
    python main.py --drive                      # đọc video từ thư mục Drive mặc định
    python main.py --drive ID_THU_MUC --upload  # thư mục khác, rồi upload video tai nạn
"""
import argparse
import csv
import shutil
from pathlib import Path

from thuattoan.alarm.alarm import FREEZE_S, Alarm
from thuattoan.config import CONFIG
from thuattoan.report import report
from thuattoan.win_loss import win_loss

ROOT = Path(__file__).resolve().parent
VIDEO_EXT = {".mp4", ".avi", ".mov", ".mkv"}
DEFAULTS = {"input": "video_inputt", "model": "best.pt", "output": "runs/main",
            "save_video": True, "upload": False}


def settings():
    """Mục `main` trong config.yaml; đường dẫn tương đối tính từ thư mục dự án."""
    user = CONFIG.get("main") or {}
    unknown = set(user) - set(DEFAULTS)
    if unknown:
        raise SystemExit(f"config.yaml: không có tham số main.{', main.'.join(sorted(unknown))}")
    cfg = {**DEFAULTS, **user}
    for key in ("input", "model", "output"):
        cfg[key] = ROOT / cfg[key]
    return cfg


def video_folder(out_dir, stem, used):
    """Thư mục riêng cho 1 video; hai video trùng tên trong một lượt thì thêm _2, _3..."""
    name, n = stem, 2
    while name.lower() in used:
        name, n = f"{stem}_{n}", n + 1
    used.add(name.lower())
    return out_dir / name


def find_videos(paths):
    """Nhận file hoặc thư mục, trả về danh sách video."""
    videos = []
    for p in map(Path, paths):
        if p.is_dir():
            videos += sorted(f for f in p.iterdir() if f.suffix.lower() in VIDEO_EXT)
        else:
            videos.append(p)
    return videos


def conclude(name, rows, records):
    """Chỉ kết luận có tai nạn khi đạt cả bước 1 (bỏ phiếu) và bước 2 (CCTV/dashcam)."""
    step1 = [f"{r['start_s']}-{r['end_s']}s" for r in rows if r["result"] == "accident"]
    step2 = bool(records)
    lines = [f"Video: {name}",
             f"Bước 1 (bỏ phiếu): {'ĐẠT tại ' + ', '.join(step1) if step1 else 'KHÔNG ĐẠT'}",
             "Bước 2 (CCTV/dashcam): " + ("ĐẠT tại " + ", ".join(f"{r['time']:.1f}s" for r in records)
                                          if step2 else "KHÔNG ĐẠT" if step1 else "không xét"),
             f"KẾT LUẬN: {'CÓ TAI NẠN' if step1 and step2 else 'CHƯA ĐỦ ĐIỀU KIỆN KẾT LUẬN TAI NẠN'}"]
    lines += [f"Clip: alarms/{r['clip'].name}" for r in records if r["clip"]]
    return "\n".join(lines)


def process(video, model, out_dir, make_video, upload, service=None):
    """Xử lý 1 video đã có trên máy, ghi mọi kết quả vào out_dir. Trả về dòng tổng hợp."""
    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(out_dir / "alarms", ignore_errors=True)    # bỏ cảnh của lần chạy trước
    alarm = Alarm(video, out_dir / "alarms")
    rows = win_loss.run(video, model, alarm)
    win_loss.save_csv(out_dir / "windows.csv", rows)
    times = [round(r["time"], 2) for r in alarm.records]
    report.save_chart(out_dir / "chart.png", rows, video.name, times, FREEZE_S, win_loss.WIN_RATIO)
    if make_video:
        report.save_video(out_dir / "result.mp4", video, rows)
    hits = alarm.records
    text = conclude(video.name, rows, hits)
    (out_dir / "ket_luan.txt").write_text(text + "\n", encoding="utf-8-sig")
    print(f"\n{text}")
    error = ""
    if upload and hits:
        from thuattoan.google_drive.drive_upload import upload_accidents

        if upload_accidents([video], service).get(video.name) is None:
            error = "upload thất bại"
    return {
        "video": video.name,
        "folder": out_dir.name,
        "accident_windows": sum(r["result"] == "accident" for r in rows),
        "confirmed": bool(hits),
        "conclusion": text.split("KẾT LUẬN: ")[1].split("\n")[0],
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
    summary, used = [], set()
    for name, fetch, temporary in jobs:
        print(f"\n===== {name} =====")
        folder = video_folder(out_dir, Path(name).stem, used)
        video = None
        try:
            video = fetch()
            summary.append(process(video, model, folder, make_video, upload, service))
        except Exception as e:
            print(f"LỖI: {e}\nKẾT LUẬN: KHÔNG XỬ LÝ ĐƯỢC")
            folder.mkdir(parents=True, exist_ok=True)     # không để lại kết luận cũ
            (folder / "ket_luan.txt").write_text(
                f"Video: {name}\nKẾT LUẬN: KHÔNG XỬ LÝ ĐƯỢC ({e})\n", encoding="utf-8-sig")
            summary.append({"video": name, "folder": folder.name, "accident_windows": "", "confirmed": "",
                            "times_s": "", "error": str(e),
                            "conclusion": "KHÔNG XỬ LÝ ĐƯỢC"})
        finally:
            if temporary:                           # xoá bản tải tạm, kể cả khi lỗi
                for d in (ROOT / "_tmp_video").glob("*"):
                    shutil.rmtree(d, ignore_errors=True)
        win_loss.save_csv(out_dir / "summary.csv", summary)   # lưu sau mỗi video
    return summary


def main():
    cfg = settings()
    ap = argparse.ArgumentParser()
    ap.add_argument("videos", nargs="*", help="file/thư mục trên máy (mặc định: main.input trong config.yaml)")
    ap.add_argument("--drive", nargs="?", const="", metavar="ID_THU_MUC", help="đọc video từ Google Drive")
    ap.add_argument("--model", default=str(cfg["model"]), help="model accident / no accident")
    ap.add_argument("--out", default=cfg["output"])
    ap.add_argument("--upload", action="store_true", default=cfg["upload"], help="upload video có tai nạn lên Drive")
    ap.add_argument("--no-video", action="store_true", default=not cfg["save_video"], help="không xuất video MP4")
    ap.add_argument("--frames-per-s", type=int, default=win_loss.FRAMES_PER_S,
                    help="số khung lấy mỗi giây để bỏ phiếu")
    a = ap.parse_args()
    if a.frames_per_s < 1:
        ap.error("--frames-per-s phải >= 1")
    win_loss.FRAMES_PER_S = a.frames_per_s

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
        videos = find_videos(a.videos or [cfg["input"]])
        if not videos:
            raise SystemExit("Không tìm thấy video nào.")
        jobs = local_jobs(videos)

    from ultralytics import YOLO

    model = YOLO(a.model)
    print("Lớp của model:", model.names)
    win_loss.check_classes(model.names)
    summary = run_all(jobs, model, a.out, not a.no_video, a.upload, service)

    print("\n===== TỔNG HỢP =====")
    if not summary:
        print("Không có video nào được xử lý.")
    for s in summary:
        note = f" (LỖI: {s['error']})" if s["error"] else ""
        print(f"{s['video']}: {s['conclusion']}{note}")
    print(f"Kết quả lưu tại: {a.out} (mỗi video một thư mục)")


if __name__ == "__main__":
    main()
"""Xuất biểu đồ PNG và video MP4 từ kết quả win_loss (rows)."""
import ast
import os
import shutil
import subprocess
from pathlib import Path

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

COLORS = {"accident": "#d62728", "no_accident": "#2ca02c", "unknow": "#7f7f7f"}


def save_chart(path, rows, title, alarms=(), freeze_s=30.0, win_ratio=0.7):
    """Trên: biến thiên độ tin cậy theo thời gian. Dưới: tỷ lệ phiếu. Kèm mốc báo động."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 6.5), sharex=True)
    series = sorted({p[0]: p for r in rows for p in r["series"]}.values())   # bỏ điểm trùng giữa các cửa sổ
    if series:
        t, acc, no = zip(*series)
        ax1.plot(t, acc, color=COLORS["accident"], marker=".", lw=1.2, label="accident")
        ax1.plot(t, no, color=COLORS["no_accident"], marker=".", lw=1, alpha=.7, label="no_accident")
    mid = [(r["start_s"] + r["end_s"]) / 2 for r in rows]
    ratio = [100 * r["accident"] / max(r["frames"], 1) for r in rows]
    ax2.plot(mid, ratio, color=COLORS["accident"], marker="o", lw=1.5, label="% khung accident")
    ax2.axhline(100 * win_ratio, color="black", ls="--", lw=.8, label=f"ngưỡng {win_ratio:.0%}")
    for r, x, y in zip(rows, mid, ratio):
        if r["camera"]:
            ax2.annotate(r["camera"], (x, y), textcoords="offset points", xytext=(0, 6),
                         ha="center", fontsize=8)
    for n, a in enumerate(alarms):
        for ax in (ax1, ax2):
            ax.axvline(a, color="red", lw=2, label="báo động" if n == 0 else None)
            ax.axvspan(a, a + freeze_s, color="orange", alpha=.15,
                       label=f"khoá {freeze_s:.0f}s" if n == 0 else None)
    ax1.set(ylim=(0, 1.05), ylabel="độ tin cậy", title=title)
    ax2.set(ylim=(0, 115), ylabel="% số khung", xlabel="thời gian (s)")
    if rows:
        ax2.set_xlim(0, rows[-1]["end_s"])
    ax1.legend(loc="upper right", fontsize=8)
    ax2.legend(loc="upper right", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def _ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return None


def save_video(path, video_path, rows):
    """Video MP4 có dải trạng thái theo từng cửa sổ; khoanh vị trí va chạm nếu có."""
    path = Path(path).with_suffix(".mp4")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.stem + "_tmp.mp4")
    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    out = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    i, k = 0, 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        while k + 1 < len(rows) and i / fps >= rows[k]["end_s"]:
            k += 1
        if rows:
            r = rows[k]
            bgr = {"accident": (0, 0, 255), "no_accident": (0, 160, 0), "unknow": (110, 110, 110)}
            text = f"{Path(video_path).name} | {i / fps:6.1f}s {r['result']}"
            if r["camera"]:
                text += f" | {r['camera']}"
            if r["alarm"]:
                text += f" | alarm={r['alarm']}"
            cv2.rectangle(frame, (0, 0), (size[0], 26), bgr[r["result"]], -1)
            cv2.putText(frame, text, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, .5, (255, 255, 255), 1)
            if r["position"] and r["alarm"] == "new":
                pos = r["position"]
                pos = ast.literal_eval(pos) if isinstance(pos, str) else pos
                cv2.circle(frame, tuple(map(int, pos)), 28, (0, 0, 255), 3)
        out.write(frame)
        i += 1
    cap.release()
    out.release()

    return to_h264(tmp, path)


def to_h264(tmp, path):
    """OpenCV ghi codec mp4v; chuyển sang H.264 để trình duyệt / VS Code xem được."""
    tmp, path = Path(tmp), Path(path)
    exe = _ffmpeg()
    if exe:
        cmd = [exe, "-y", "-loglevel", "error", "-i", str(tmp), "-c:v", "libx264",
               "-pix_fmt", "yuv420p", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", str(path)]
        if subprocess.run(cmd).returncode == 0:
            tmp.unlink()
            return path
    os.replace(tmp, path)
    print("  Không chuyển được sang H.264 (pip install imageio-ffmpeg); giữ codec mp4v.")
    return path
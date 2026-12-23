"""Phát hiện chuyển cảnh bằng histogram H-S (lưới 3x3, 16x16 bin).

Dùng ở nơi khác (chạy từ thư mục gốc dự án):
    from thuattoan.histogram.histogram import histogram_diff, is_scene_change
"""
import csv
from pathlib import Path

import cv2
import numpy as np

from thuattoan.config import apply

FRAME_SIZE = (448, 336)  # (rộng, cao): mọi khung được đưa về cỡ này
GRID = 3
BINS = [16, 16]        # số bin cho H, S
THRESHOLD = 0.4        # ngưỡng cố định khi chỉ so 2 khung
CUT_K, CUT_FLOOR = 6.0, 0.28
CUT_WINDOW_S, MIN_SCENE_S = 2.0, 1.0
apply("histogram", globals())


# ---------- Hàm lõi ----------
def _frame_hists(frame):
    frame = cv2.resize(frame, FRAME_SIZE, interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    h, w = hsv.shape[:2]
    hists = []
    for i in range(GRID):
        for j in range(GRID):
            cell = hsv[i*h//GRID:(i+1)*h//GRID, j*w//GRID:(j+1)*w//GRID]
            hist = cv2.calcHist([cell], [0, 1], None, BINS, [0, 180, 0, 256])
            cv2.normalize(hist, hist, 1, 0, cv2.NORM_L1)
            hists.append(hist)
    return hists


def histogram_diff(prev_frame, cur_frame):
    """Độ khác nhau giữa 2 khung BGR: 0 = giống, 1 = khác hẳn."""
    pairs = zip(_frame_hists(prev_frame), _frame_hists(cur_frame))
    return float(np.mean([cv2.compareHist(a, b, cv2.HISTCMP_BHATTACHARYYA) for a, b in pairs]))


def is_scene_change(prev_frame, cur_frame):
    """True nếu cur_frame khác prev_frame vượt THRESHOLD."""
    return histogram_diff(prev_frame, cur_frame) > THRESHOLD


# ---------- Xử lý cả video ----------
def video_scores(video_path, first=0, last=None):
    """Trả về (scores, fps) của đoạn [first, last); scores[t] là độ khác giữa khung first+t-1 và first+t."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise FileNotFoundError(f"Không mở được video: {video_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    cap.set(cv2.CAP_PROP_POS_FRAMES, first)
    prev, scores = None, []
    while last is None or first + len(scores) < last:
        ok, frame = cap.read()
        if not ok:
            break
        scores.append(0.0 if prev is None else histogram_diff(prev, frame))
        prev = frame
    cap.release()
    return np.array(scores), fps


def detect_cuts(scores, fps, k=CUT_K, floor=CUT_FLOOR, window_s=CUT_WINDOW_S, min_scene_s=MIN_SCENE_S):
    """Ngưỡng thích nghi (cần cả chuỗi điểm số). Trả về (cuts, thresholds)."""
    W, M = int(window_s * fps), max(1, int(min_scene_s * fps))
    thr = np.full(len(scores), floor)
    cuts = []
    for t in range(len(scores)):
        nb = np.r_[scores[max(1, t-W):t], scores[t+1:t+W+1]]
        if len(nb):
            med = np.median(nb)
            mad = 1.4826 * np.median(np.abs(nb - med))
            thr[t] = max(floor, med + k * mad)
        if scores[t] > thr[t] and scores[t] == scores[max(0, t-M):t+M+1].max():
            if not cuts or t - cuts[-1] >= M:
                cuts.append(t)
    return cuts, thr


# ---------- Xuất kết quả (tùy biến tại đây) ----------
def save_csv(path, cuts, scores, fps):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["frame", "time_s", "distance"])
        for t in cuts:
            writer.writerow([t, round(t / fps, 2), round(float(scores[t]), 3)])


def save_plot(path, cuts, scores, fps, thresholds=None):
    import matplotlib                      # chỉ cần khi vẽ
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    x = np.arange(len(scores)) / fps
    fig, ax = plt.subplots(figsize=(14, 4))
    ax.plot(x, scores, lw=.8, label="khoảng cách histogram")
    if thresholds is not None:
        ax.plot(x, thresholds, lw=.8, ls="--", label="ngưỡng")
    ax.plot(x[cuts], scores[cuts], "rv", label="điểm cắt")
    ax.set(xlabel="thời gian (s)", ylim=(0, 1))
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    import argparse

    root = Path(__file__).resolve().parents[2]
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--out", default=root / "runs" / "histogram")
    args = ap.parse_args()

    scores, fps = video_scores(args.video)
    cuts, thr = detect_cuts(scores, fps)
    name = Path(args.video).stem
    save_csv(Path(args.out) / f"{name}_cuts.csv", cuts, scores, fps)
    save_plot(Path(args.out) / f"{name}_plot.png", cuts, scores, fps, thr)
    print(f"{len(cuts)} điểm cắt: {cuts}")
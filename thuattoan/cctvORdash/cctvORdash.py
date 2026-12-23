"""Chọn thuật toán theo loại camera: CCTV (đứng yên), dashcam (di chuyển)
hoặc "khac" (không nhận diện được).

Chạy từ thư mục gốc dự án:
    python -m thuattoan.cctvORdash.cctvORdash video_inputt/v1.mp4
    python -m thuattoan.cctvORdash.cctvORdash video_inputt/v1.mp4 --mode dashcam
"""
import argparse

import cv2
import numpy as np

from thuattoan.config import apply
from thuattoan.histogram.histogram import detect_cuts, video_scores

MOVE_PX = 1.0       # nền dịch hơn mức này (khung rộng 448) thì coi là camera đang chuyển động
CCTV_MAX = 0.35     # tỉ lệ mẫu chuyển động <= mức này: cctv
DASH_MIN = 0.8      # tỉ lệ mẫu chuyển động >= mức này: dashcam; ở giữa: khac
MIN_SAMPLES = 3     # ít mẫu đo hơn mức này: khac
STEP_S = 0.2        # khoảng cách giữa 2 khung được so sánh
apply("camera_type", globals())


def camera_motion(prev_frame, cur_frame):
    """Độ dịch chuyển trung vị (pixel) của các điểm đặc trưng; None nếu không đo được."""
    def prep(f):
        g = cv2.cvtColor(cv2.resize(f, (448, 336)), cv2.COLOR_BGR2GRAY)
        return g[30:280, 20:428]        # bỏ logo, chữ chạy ở viền

    a, b = prep(prev_frame), prep(cur_frame)
    pts = cv2.goodFeaturesToTrack(a, maxCorners=200, qualityLevel=0.01, minDistance=8)
    if pts is None:
        return None
    nxt, ok, _ = cv2.calcOpticalFlowPyrLK(a, b, pts, None)
    good = ok.ravel() == 1
    if good.sum() < 20:
        return None
    return float(np.median(np.linalg.norm((nxt - pts).reshape(-1, 2)[good], axis=1)))


def classify_segment(video_path, start, end, fps):
    """Trả về ("cctv" | "dashcam" | "khac", tỉ lệ mẫu chuyển động)."""
    step = max(1, int(round(STEP_S * fps)))
    cap = cv2.VideoCapture(str(video_path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, start)
    prev, motions = None, []
    for i in range(start, end):
        ok, frame = cap.read()
        if not ok:
            break
        if (i - start) % step:
            continue
        if prev is not None:
            m = camera_motion(prev, frame)
            if m is not None:
                motions.append(m)
        prev = frame
    cap.release()
    if len(motions) < MIN_SAMPLES:
        return "khac", None
    ratio = float(np.mean(np.array(motions) > MOVE_PX))
    if ratio <= CCTV_MAX:
        return "cctv", ratio
    if ratio >= DASH_MIN:
        return "dashcam", ratio
    return "khac", ratio


# ---------- Gắn thuật toán của bạn vào đây ----------
_detector = False
_cctv_detector = None


def run_cctv(video_path, start, end, scene=None):
    from thuattoan.cctv.cctv import analyze, load_detector

    global _cctv_detector
    if _cctv_detector is None:                   # chỉ nạp YOLO một lần
        _cctv_detector = load_detector()
    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    cap.release()
    res = analyze(video_path, end / fps, _cctv_detector, scene=scene)
    print(f"   -> cctv, mốc {end / fps:.2f}s: {res['accident']}  vị trí {res['position']}")
    return res


def run_dashcam(video_path, start, end, scene=None):
    from thuattoan.dashcam.dash_cam import LOOKBACK_S, has_accident, load_detector

    global _detector
    if _detector is False:                       # chỉ nạp YOLO một lần
        _detector = load_detector()
    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    cap.release()
    lookback = LOOKBACK_S if scene is None else min(LOOKBACK_S, (end - scene[0]) / fps)
    result = has_accident(video_path, end / fps, _detector, lookback)
    print(f"   -> dashcam, mốc {end / fps:.2f}s: {result}")
    return result


def run_other(video_path, start, end, scene=None):
    print(f"   -> không nhận diện được, bỏ qua khung {start}..{end - 1}")


HANDLERS = {"cctv": run_cctv, "dashcam": run_dashcam, "khac": run_other}


def solve(video_path, mode="auto"):
    """Chia video thành cảnh, chọn thuật toán cho từng cảnh."""
    scores, fps = video_scores(video_path)
    cuts, _ = detect_cuts(scores, fps)
    bounds = [0, *cuts, len(scores)]
    results = []
    for start, end in zip(bounds, bounds[1:]):
        if mode == "auto":
            kind, ratio = classify_segment(video_path, start, end, fps)
        else:
            kind, ratio = mode, None
        info = "" if ratio is None else f" (chuyển động {ratio:.0%})"
        print(f"{start / fps:6.2f}s - {end / fps:6.2f}s: {kind}{info}")
        HANDLERS[kind](video_path, start, end)
        results.append((start, end, kind))
    return results


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--mode", choices=["auto", "cctv", "dashcam", "khac"], default="auto")
    args = ap.parse_args()
    solve(args.video, args.mode)
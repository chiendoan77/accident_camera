"""Xác nhận tai nạn trên dashcam: lùi lại LOOKBACK_S giây trước mốc accident và xét 3 tín hiệu.

  1. boxes : box người/xe phóng to đột ngột (lao vào nhau)
  2. flow  : optical flow, tỉ lệ pixel chuyển động lệch khỏi nền tăng vọt
  3. shake : camera giật (chuyển động toàn khung đổi đột ngột)

True khi có ít nhất 2 tín hiệu cách nhau không quá MERGE_S giây.

    from thuattoan.dashcam.dash_cam import has_accident
    has_accident("video_inputt/v1.mp4", "00:53")            # xét 00:48 - 00:53
    python -m thuattoan.dashcam.dash_cam video_inputt/v1.mp4 00:53 --debug runs/dashcam/v1.mp4
"""
import argparse
from pathlib import Path

import cv2
import numpy as np

from thuattoan.config import apply
from thuattoan.histogram.histogram import histogram_diff

LOOKBACK_S = 5.0     # xét bao nhiêu giây trước mốc accident (đặt 3.0 nếu muốn 00:53 -> 00:50)
MERGE_S = 1.0
SIZE = (448, 336)
REF_FPS = 15         # vận tốc quy về "pixel / (1/15 giây)"
CUT_DIFF = 0.4       # khác histogram hơn mức này: chuyển cảnh, bỏ qua cặp khung
SPIKE_K = 6.0        # vượt median + K*MAD của đoạn mới coi là đột biến
SHAKE_PX = 6.0       # mức giật tối thiểu
RES_PX = 3.0         # pixel lệch nền hơn mức này được coi là chuyển động bất thường
FLOW_MIN = 0.12      # ít nhất 12% pixel bất thường
BOX_GROWTH = 1.06    # cạnh box lớn thêm 6% mỗi 1/15 giây
BOX_MIN_AREA = 0.02  # bỏ box nhỏ hơn 2% khung hình
VEHICLES = (0, 1, 2, 3, 5, 7)   # lớp COCO: người, xe đạp, ô tô, xe máy, xe buýt, xe tải
WEIGHTS = "yolov8n.pt"
apply("dashcam", globals())


def to_seconds(t):
    """Nhận 53, 53.0 hoặc "00:53"."""
    if isinstance(t, str):
        sec = 0.0
        for part in t.split(":"):
            sec = sec * 60 + float(part)
        return sec
    return float(t)


def load_detector(weights=WEIGHTS):
    """YOLO để lấy box người/xe; None nếu chưa cài ultralytics."""
    try:
        from ultralytics import YOLO
    except ImportError:
        print("Chưa cài ultralytics: bỏ tín hiệu boxes, cần cả flow và shake.")
        return None
    return YOLO(weights)


def _boxes(detector, frame):
    r = detector(frame, verbose=False)[0]
    return [b for b, c in zip(r.boxes.xyxy.tolist(), r.boxes.cls.tolist()) if int(c) in VEHICLES]


def _iou(a, b):
    w = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    union = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - w*h
    return w * h / union if union > 0 else 0.0


def _growth(history, fps):
    """Tốc độ phóng to lớn nhất của các box, so với box cùng vật vài khung trước."""
    if len(history) < 4:
        return 1.0
    old, new, best = history[-4], history[-1], 1.0
    for b in new:
        area = (b[2]-b[0]) * (b[3]-b[1])
        if area < BOX_MIN_AREA * SIZE[0] * SIZE[1] or not old:
            continue
        a = max(old, key=lambda o: _iou(o, b))
        if _iou(a, b) < 0.3:
            continue
        ratio = np.sqrt(area / max(1.0, (a[2]-a[0]) * (a[3]-a[1])))
        best = max(best, float(ratio ** (fps / REF_FPS / 3)))
    return best


def _flow_image(flow):
    """Ảnh màu của optical flow: màu = hướng, độ sáng = tốc độ."""
    mag, ang = cv2.cartToPolar(flow[..., 0], flow[..., 1])
    hsv = np.full((*mag.shape, 3), 255, np.uint8)
    hsv[..., 0] = (ang * 90 / np.pi).astype(np.uint8)
    hsv[..., 2] = np.clip(mag * 25, 0, 255).astype(np.uint8)
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)


def _spikes(values, valid, minimum):
    v = values[valid]
    med = np.median(v)
    limit = max(minimum, med + SPIKE_K * 1.4826 * np.median(np.abs(v - med)))
    return np.where(valid & (values > limit))[0]


def analyze(video_path, accident_time, detector=None, lookback_s=LOOKBACK_S, debug_path=None):
    """Trả về {"accident": bool, "window": (từ, đến), "time": giây, "signals": {tên: [giây]}}."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise FileNotFoundError(f"Không mở được video: {video_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    end_s = to_seconds(accident_time)
    start_s = max(0.0, end_s - lookback_s)
    first, last = int(round(start_s * fps)), int(round(end_s * fps))
    cap.set(cv2.CAP_PROP_POS_FRAMES, first)

    k = fps / REF_FPS
    y0, y1, x0, x1 = 30, 280, 20, 428                # bỏ logo, chữ chạy ở viền
    prev_bgr = prev = writer = None
    motion, residual, growth, valid, history = [], [], [], [], []
    for _ in range(first, last):
        ok, frame = cap.read()
        if not ok:
            break
        bgr = cv2.resize(frame, SIZE)
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        boxes = _boxes(detector, bgr) if detector else []
        if prev is not None:
            flow = cv2.calcOpticalFlowFarneback(prev, gray, None, 0.5, 4, 31, 3, 7, 1.5, 0)
            roi = flow[y0:y1, x0:x1] * k
            med = np.median(roi.reshape(-1, 2), axis=0)          # chuyển động của camera
            ok_pair = histogram_diff(prev_bgr, bgr) <= CUT_DIFF
            if not ok_pair:
                history = []                                     # không so box qua chuyển cảnh
            history.append(boxes)
            valid.append(ok_pair)
            motion.append(med)
            residual.append(float(np.mean(np.linalg.norm(roi - med, axis=2) > RES_PX)))
            growth.append(_growth(history, fps))
            if debug_path:
                view = bgr.copy()
                for b in boxes:
                    cv2.rectangle(view, (int(b[0]), int(b[1])), (int(b[2]), int(b[3])), (0, 255, 0), 2)
                if writer is None:
                    Path(debug_path).parent.mkdir(parents=True, exist_ok=True)
                    writer = cv2.VideoWriter(str(debug_path), cv2.VideoWriter_fourcc(*"mp4v"),
                                             fps, (SIZE[0] * 2, SIZE[1]))
                writer.write(np.hstack([view, _flow_image(flow * k)]))
        else:
            history.append(boxes)
        prev_bgr, prev = bgr, gray
    cap.release()
    if writer:
        writer.release()

    result = {"accident": False, "window": (round(start_s, 2), round(end_s, 2)),
              "time": None, "signals": {"boxes": [], "flow": [], "shake": []}}
    valid = np.array(valid, bool)
    if valid.sum() < 5:
        return result

    motion = np.array(motion)
    jolt = np.r_[0.0, np.linalg.norm(np.diff(motion, axis=0), axis=1)]
    both = valid & np.r_[False, valid[:-1]]
    idx = {
        "shake": _spikes(jolt, both, SHAKE_PX) if both.any() else [],
        "flow": _spikes(np.array(residual), valid, FLOW_MIN),
        "boxes": np.where(valid & (np.array(growth) > BOX_GROWTH))[0],
    }
    times = {name: [round(float(first + i + 1) / fps, 2) for i in v] for name, v in idx.items()}
    result["signals"] = times

    for t in sorted(sum(times.values(), [])):
        near = [n for n, v in times.items() if any(0 <= x - t <= MERGE_S for x in v)]
        if len(near) >= 2:
            result.update(accident=True, time=t)
            break
    return result


def has_accident(video_path, accident_time, detector=None, lookback_s=LOOKBACK_S):
    return analyze(video_path, accident_time, detector, lookback_s)["accident"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("time", help='mốc accident, ví dụ "00:53"')
    ap.add_argument("--lookback", type=float, default=LOOKBACK_S)
    ap.add_argument("--weights", default=WEIGHTS)
    ap.add_argument("--debug", help="xuất video box + optical flow để kiểm tra")
    a = ap.parse_args()
    res = analyze(a.video, a.time, load_detector(a.weights), a.lookback, a.debug)
    print(res["accident"], res)
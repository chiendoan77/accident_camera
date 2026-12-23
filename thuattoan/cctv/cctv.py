"""Xác nhận tai nạn trên CCTV: theo dõi xe/người bằng ByteTrack và tìm cú dừng đột ngột.

Xét đoạn [mốc - 5s, mốc + 3s]. Một ID bị coi là bất thường khi:
  - đang chạy >= MOVE_KMH,
  - tụt xuống <= STOP_KMH chỉ trong DROP_S giây (đèn đỏ, đỗ xe giảm từ từ nên không tính),
  - và đứng nguyên ít nhất HOLD_S giây.

km/h là ƯỚC LƯỢNG theo kích thước box (chưa hiệu chuẩn camera).

    from thuattoan.cctv.cctv import has_accident
    python -m thuattoan.cctv.cctv video_inputt/v1.mp4 00:53 --debug runs/cctv/v1.mp4
"""
import argparse
from pathlib import Path

import cv2
import numpy as np

from thuattoan.config import apply

BEFORE_S, AFTER_S = 5.0, 3.0
MOVE_KMH = 15.0      # trước đó phải chạy ít nhất chừng này
STOP_KMH = 3.0       # sau đó còn tối đa chừng này
DROP_S = 1.0         # thời gian tụt tốc tối đa
HOLD_S = 0.8         # phải đứng yên tiếp ít nhất chừng này
CONF = 0.15
IMGSZ = 960          # phóng to khung để bắt được xe nhỏ trong video độ phân giải thấp
# lớp COCO -> kích thước thật ước lượng (m) ứng với sqrt(rộng * cao) của box
WEIGHTS = "yolov8s.pt"
LINK_GAP_S = 0.5     # ID mất rồi ID mới hiện ra trong khoảng này thì có thể là cùng một xe
LINK_DIST = 1.5      # và tâm lệch không quá chừng này lần kích thước box
SIZE_M = {0: 0.9, 1: 1.3, 2: 2.5, 3: 1.3, 5: 5.0, 7: 4.0}
apply("cctv", globals())


def to_seconds(t):
    """Nhận 53, 53.0 hoặc "00:53"."""
    if isinstance(t, str):
        sec = 0.0
        for part in t.split(":"):
            sec = sec * 60 + float(part)
        return sec
    return float(t)


def load_detector(weights=WEIGHTS):
    from ultralytics import YOLO          # CCTV bắt buộc cần YOLO + ByteTrack
    return YOLO(weights)


def _track(video_path, first, last, detector):
    """Chạy ByteTrack; trả về ({id: {frame: (box, cls)}}, (rộng, cao))."""
    cap = cv2.VideoCapture(str(video_path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, first)
    size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    detector.predictor = None             # đặt lại tracker, ID không dính lần gọi trước
    tracks = {}
    for i in range(first, last):
        ok, frame = cap.read()
        if not ok:
            break
        r = detector.track(frame, persist=True, tracker="bytetrack.yaml",
                           classes=list(SIZE_M), conf=CONF, imgsz=IMGSZ, verbose=False)[0]
        if r.boxes.id is None:
            continue
        for tid, box, cls in zip(r.boxes.id.tolist(), r.boxes.xyxy.tolist(), r.boxes.cls.tolist()):
            tracks.setdefault(int(tid), {})[i] = (box, int(cls))
    cap.release()
    return tracks, size


def speed_series(track, fps):
    """{frame: km/h} tính từ độ dời tâm box trong khoảng +-0,2 giây."""
    w = max(1, int(round(0.2 * fps)))
    speeds = {}
    for f in track:
        if f - w not in track or f + w not in track:
            continue
        near = [track[g] for g in range(f - w, f + w + 1) if g in track]
        px = np.median([np.sqrt((b[2]-b[0]) * (b[3]-b[1])) for b, _ in near])
        a, b = track[f - w][0], track[f + w][0]
        dist = np.hypot((b[0]+b[2] - a[0]-a[2]) / 2, (b[1]+b[3] - a[1]-a[3]) / 2)
        metres = dist * SIZE_M[track[f][1]] / max(px, 1.0)
        speeds[f] = float(metres / (2 * w / fps) * 3.6)
    return speeds


def _iou(a, b):
    w = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    union = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - w*h
    return w * h / union if union > 0 else 0.0


def link_tracks(tracks, fps):
    """Nối các ID bị đứt (xe đổ, bị che) thành một; khung bị hụt được nội suy."""
    linked = {tid: dict(tr) for tid, tr in tracks.items()}
    for tid in sorted(linked, key=lambda i: min(linked[i])):
        while tid in linked:
            end = max(linked[tid])
            box, cls = linked[tid][end]
            if cls == 0:                                   # chỉ nối xe, không nối người đi bộ
                break
            best = None
            for other, tr in linked.items():
                start = min(tr)
                b, c = tr[start]
                if other == tid or c == 0 or not 0 < start - end <= LINK_GAP_S * fps:
                    continue
                dist = np.hypot((b[0]+b[2] - box[0]-box[2]) / 2, (b[1]+b[3] - box[1]-box[3]) / 2)
                dist /= max(1.0, np.sqrt((box[2]-box[0]) * (box[3]-box[1])))
                if dist <= LINK_DIST and (best is None or dist < best[0]):
                    best = (dist, other, start, b)
            if best is None:
                break
            _, other, start, b = best
            for f in range(end + 1, start):
                k = (f - end) / (start - end)
                linked[tid][f] = ([x + (y - x) * k for x, y in zip(box, b)], cls)
            linked[tid].update(linked.pop(other))
    return linked


def find_sudden_stops(tracks, fps, size):
    """Logic thuần (không cần YOLO): danh sách ID dừng đột ngột."""
    drop, hold, half = int(round(DROP_S*fps)), int(round(HOLD_S*fps)), int(round(0.5*fps))
    events = []
    for tid, track in tracks.items():
        speeds = speed_series(track, fps)
        for t in sorted(speeds):
            if speeds[t] > STOP_KMH:
                continue
            before = [speeds[f] for f in range(t - drop - half, t - drop + 1) if f in speeds]
            after = [speeds[f] for f in range(t, t + hold + 1) if f in speeds]
            if len(before) < half // 2 + 1 or len(after) < 0.7 * hold:
                continue                      # không đủ dữ liệu (ID mới, mất dấu)
            v0, v1 = np.median(before), np.median(after)
            if v0 < MOVE_KMH or v1 > STOP_KMH:
                continue
            box = track[t][0]
            if box[0] <= 2 or box[1] <= 2 or box[2] >= size[0] - 2 or box[3] >= size[1] - 2:
                continue                      # box chạm mép: xe đang ra khỏi hình
            events.append({
                "id": tid, "frame": t, "time": round(t / fps, 2),
                "position": (int((box[0]+box[2]) / 2), int((box[1]+box[3]) / 2)),
                "box": [int(v) for v in box],
                "speed_before": round(float(v0), 1), "speed_after": round(float(v1), 1),
                "touching": [o for o, tr in tracks.items()
                             if o != tid and t in tr and _iou(box, tr[t][0]) > 0.05],
            })
            break                             # mỗi ID chỉ báo một lần
    return sorted(events, key=lambda e: e["frame"])


def save_debug(path, video_path, first, last, fps, size, tracks, events):
    """Video box + ID + km/h; box đỏ là ID dừng đột ngột."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    cap = cv2.VideoCapture(str(video_path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, first)
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    speeds = {tid: speed_series(tr, fps) for tid, tr in tracks.items()}
    bad = {e["id"]: e["frame"] for e in events}
    for i in range(first, last):
        ok, frame = cap.read()
        if not ok:
            break
        for tid, tr in tracks.items():
            if i not in tr:
                continue
            x0, y0, x1, y1 = (int(v) for v in tr[i][0])
            color = (0, 0, 255) if tid in bad and i >= bad[tid] else (0, 255, 0)
            cv2.rectangle(frame, (x0, y0), (x1, y1), color, 2)
            label = f"{tid}" + (f" {speeds[tid][i]:.0f}km/h" if i in speeds[tid] else "")
            cv2.putText(frame, label, (x0, max(12, y0 - 4)), 0, .45, color, 1)
        out.write(frame)
    cap.release()
    out.release()


def analyze(video_path, accident_time, detector=None, debug_path=None, scene=None):
    """{"accident": bool, "window", "position": (x, y) | None, "time", "events": [...]}."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise FileNotFoundError(f"Không mở được video: {video_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    cap.release()
    mark = to_seconds(accident_time)
    start_s, end_s = max(0.0, mark - BEFORE_S), mark + AFTER_S
    first, last = int(round(start_s * fps)), int(round(end_s * fps))

    if scene:                             # không theo dõi qua chuyển cảnh (scene tính theo khung)
        first, last = max(first, scene[0]), min(last, scene[1])
        start_s, end_s = first / fps, last / fps
    tracks, size = _track(video_path, first, last, detector or load_detector())
    tracks = link_tracks(tracks, fps)
    events = find_sudden_stops(tracks, fps, size)
    if debug_path:
        save_debug(debug_path, video_path, first, last, fps, size, tracks, events)
    main_event = events[0] if events else None
    return {"accident": bool(events), "window": (round(start_s, 2), round(end_s, 2)),
            "position": main_event and main_event["position"],
            "time": main_event and main_event["time"], "events": events}


def has_accident(video_path, accident_time, detector=None):
    return analyze(video_path, accident_time, detector)["accident"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("time", help='mốc accident, ví dụ "00:53"')
    ap.add_argument("--weights", default=WEIGHTS)
    ap.add_argument("--debug", help="xuất video box + ID + km/h")
    a = ap.parse_args()
    res = analyze(a.video, a.time, load_detector(a.weights), a.debug)
    print(res["accident"], res)
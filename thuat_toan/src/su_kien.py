import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .accident_2s import Accident2s


def load_roi(path):
    points = np.asarray(json.loads(Path(path).read_text(encoding="utf-8-sig")), dtype=np.float32)
    if (points.ndim != 2 or points.shape[1] != 2 or len(points) < 3
            or not np.isfinite(points).all() or cv2.contourArea(points) <= 0):
        raise ValueError("ROI phải là đa giác có diện tích dương với ít nhất 3 điểm [x, y].")
    return points


def iou(a, b):
    width = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    height = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = width * height
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.


@dataclass
class Track:
    box: list
    last: float
    ident: int


def inside_roi(box, roi):
    point = ((box[0] + box[2]) / 2, box[3])
    return roi is None or cv2.pointPolygonTest(roi, point, False) >= 0


def track_boxes(boxes, active, next_id, t, min_iou):
    free = active.copy()
    matched = []
    for box in boxes:
        track = max(free, key=lambda e: iou(e.box, box), default=None)
        if track and iou(track.box, box) >= min_iou:
            free.remove(track)
            track.box, track.last = box, t
        else:
            track = Track(box, t, next_id)
            next_id += 1
            active.append(track)
        matched.append(track.ident)
    return matched, next_id


def find_events(data, cam, cfg, roi=None, timeline=None):
    detector = Accident2s(data["fps"], cfg)
    active, next_id = [], 1
    for i, (t, correlation, boxes) in enumerate(data["samples"]):
        boxes = [box for box in boxes if inside_roi(box, roi)]
        score = max((box[4] for box in boxes), default=None)
        streak = detector.update(t, score)
        if timeline is not None:
            matched = []
            if cam == "cctv":
                if correlation < cfg["scene_correlation"]:
                    active.clear()
                active = [track for track in active if t - track.last < detector.window]
                matched, next_id = track_boxes(boxes, active, next_id, t, cfg["cameras"][cam]["iou"])
            timeline.append(dict(frame=data["indices"][i], time=t, score=score or 0.,
                                 ids=matched, flow=data["flow"][i], threshold=cfg["confidence"],
                                 streak=streak, rate=detector.rate, ready=int(detector.current is not None)))
    return detector.events


def plan_clips(events, duration, fps, cfg):
    clips = []
    for event in sorted(events, key=lambda e: e["time"]):
        # Mốc kết thúc loại trừ nên lấy hết khung đã kích hoạt cảnh báo.
        window_end = min(duration, max(cfg["window_s"], event["time"] + 1 / fps))
        window_start = max(0., window_end - cfg["window_s"])
        start = max(0., window_start - cfg["pre_s"])
        end = min(duration, window_end + cfg["post_s"])
        notes = []
        for part, missing in (("trước", cfg["pre_s"] - window_start),
                              ("cửa sổ", cfg["window_s"] - duration),
                              ("sau", window_end + cfg["post_s"] - duration)):
            if round(missing, 3) > 0:
                notes.append(f"Thiếu {missing:.3f} giây phần {part}")
        clips.append(dict(start=start, end=end, window_start=window_start, window_end=window_end,
                          time=event["time"], level=event["level"], conf=event["conf"],
                          note=". ".join(notes)))
    return clips

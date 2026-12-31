import json
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np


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
    start: float
    box: list
    last: float
    ident: int
    hits: deque = field(default_factory=deque)
    record: dict = None


def level(track, t, count, step, camera, fast, cfg):
    window = camera["window_s"]
    while track.hits and round(t - track.hits[0][0], 9) >= window:
        track.hits.popleft()
    if not track.hits:
        return None
    scores = [s for _, s in track.hits]
    if (round(t - track.start + step, 9) >= window
            and len(scores) >= max(cfg["min_hits"], cfg["min_ratio"] * count)
            and sum(scores) / len(scores) >= cfg["mean_slow"]
            and max(scores) >= camera["peak"]):
        return "xac_nhan"
    recent = [s for ts, s in track.hits if round(t - ts, 9) < fast["window_s"]]
    if (len(recent) >= fast["hits"] and sum(recent) / len(recent) >= cfg["mean_fast"]
            and max(recent) >= camera["peak"]):
        return "nghi_ngo"
    return None


def inside_roi(box, roi):
    point = ((box[0] + box[2]) / 2, box[3])
    return roi is None or cv2.pointPolygonTest(roi, point, False) >= 0


def find_events(data, cam, cfg, roi=None, timeline=None):
    camera = cfg["cameras"][cam]
    window = camera["window_s"]
    step = 1 / min(cfg["target_fps"], data["fps"])
    fast = cfg["low_fps"] if data["fps"] < cfg["low_fps"]["below"] else cfg["fast"]
    events, active, frames = [], [], deque()
    next_id = 1
    for i, (t, correlation, boxes) in enumerate(data["samples"]):
        if correlation < cfg["scene_correlation"]:
            active.clear()
            frames.clear()
        frames.append(t)
        while frames and round(t - frames[0], 9) >= window:
            frames.popleft()
        active = [e for e in active if round(t-e.last, 9) < (
            camera["cooldown_s"] if e.record else window)]
        free = active.copy()
        matched = []
        score = 0.
        for box in boxes:
            if box[4] < cfg["confidence"] or not inside_roi(box, roi):
                continue
            track = max(free, key=lambda e: iou(e.box, box), default=None)
            if track and iou(track.box, box) >= camera["iou"]:
                free.remove(track)
            else:
                track = Track(t, box, t, next_id)
                next_id += 1
                active.append(track)
            matched.append(track.ident)
            score = max(score, box[4])
            track.box, track.last = box, t
            track.hits.append((t, box[4]))

        if timeline is not None:
            timeline.append(dict(frame=data["indices"][i], time=t, score=score,
                                 ids=matched, flow=data["flow"][i]))
        for track in active:
            status = level(track, t, len(frames), step, camera, fast, cfg)
            if status is None:
                continue
            conf = max(s for _, s in track.hits)
            if track.record is None:
                track.record = dict(start=track.start, time=t, level=status, conf=conf)
                events.append(track.record)
            else:
                track.record["conf"] = max(conf, track.record["conf"])
                if status == "xac_nhan" and track.record["level"] == "nghi_ngo":
                    track.record.update(level=status, time=t)
    return events


def merge_clips(events, duration, cfg):
    clips = []
    for event in sorted(events, key=lambda e: e["start"]):
        start = max(0., event["start"] - cfg["pre_s"])
        end = min(duration, event["time"] + cfg["post_s"])
        if clips and start <= clips[-1]["end"]:
            clip = clips[-1]
            clip["end"] = max(clip["end"], end)
            clip["conf"] = max(clip["conf"], event["conf"])
            if event["level"] == "xac_nhan":
                clip["level"] = "xac_nhan"
        else:
            clips.append(dict(start=start, end=end, level=event["level"], conf=event["conf"]))
    return clips

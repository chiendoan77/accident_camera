from collections import defaultdict, deque
from math import hypot
from pathlib import Path
from types import SimpleNamespace

import yaml
from ultralytics.trackers.byte_tracker import BYTETracker
from ultralytics.utils.checks import check_yaml

from .b2_winloss import model


def analyze(frames, fps, cfg):
    settings = yaml.safe_load(Path(check_yaml(cfg["config"])).read_text(encoding="utf8"))
    if settings["tracker_type"] != "bytetrack":
        raise ValueError("Cần cấu hình ByteTrack")
    settings.update({k: cfg[k] for k in settings if k in cfg})
    tracker = BYTETracker(SimpleNamespace(**settings))
    detector = model(cfg["detector_model"])
    tracks = defaultdict(list)
    history = defaultdict(deque)
    distance = max(1, round(fps * cfg["speed_smoothing_s"]))
    reverse = frames[::-1]
    for start in range(0, len(reverse), cfg["batch"]):
        batch = reverse[start:start + cfg["batch"]]
        results = detector.predict([im for _, im in batch], imgsz=cfg["imgsz"],
                                   classes=cfg["classes"], conf=settings["track_low_thresh"], verbose=False)
        for (i, frame), result in zip(batch, results, strict=True):
            for left, top, right, bottom, ident, *_ in tracker.update(result.boxes.cpu().numpy(), frame):
                ident = int(ident)
                x, y = float(left + right) / 2, float(top + bottom) / 2
                points = history[ident]
                while len(points) > 1 and points[0][0] - i > distance:
                    points.popleft()
                speed = ""
                if points:
                    j, u, v = points[0]
                    speed = hypot(x - u, y - v) * fps / (j - i)
                points.append((i, x, y))
                tracks[i].append((ident, x, y, speed))
    return tracks
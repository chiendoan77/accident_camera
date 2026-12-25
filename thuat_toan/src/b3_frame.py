from dataclasses import dataclass

import cv2
import numpy as np

from .b1_upscale import capture


@dataclass
class Scenes:
    diff: np.ndarray
    ids: np.ndarray
    valid: list
    excluded: list
    channels: list


def presenter_ranges(hits, fps, count, step, cfg):
    gap = round(cfg["presenter_gap_s"] * fps)
    pad = round(cfg["presenter_pad_s"] * fps)
    spans = []
    for i in hits:
        end = min(count, i + step)
        if spans and i - spans[-1][1] <= gap:
            spans[-1][1] = end
        else:
            spans.append([i, end])
    return [(max(0, a - pad), min(count, b + pad)) for a, b in spans
            if b - a >= round(fps * cfg["presenter_min_seconds"])]


def analyze(path, fps, cfg, channels):
    size = tuple(cfg["size"])
    idx = ["HSV".index(c) for c in channels]
    bins = [cfg["bins"][i] for i in idx]
    ranges = [v for i in idx for v in (0, 180 if i == 0 else 256)]
    face = cv2.FaceDetectorYN_create(cfg["presenter_model"], "", size, cfg["presenter_confidence"])
    step = max(1, round(fps * cfg["presenter_step_s"]))
    min_area = np.prod(size) * cfg["presenter_face_area_ratio"]
    prev, diffs, hits = None, [], []
    with capture(path) as cap:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            small = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
            i = len(diffs)
            if i % step == 0:
                faces = face.detect(small)[1]
                if faces is not None and any(w * h >= min_area for w, h in faces[:, 2:4]):
                    hits.append(i)
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], idx, None, bins, ranges).reshape(-1, 1)
            diff = 0. if prev is None else cv2.compareHist(prev, hist, cv2.HISTCMP_BHATTACHARYYA)
            diffs.append(diff)
            prev = hist
    n = len(diffs)
    if not n:
        raise ValueError("Không đọc được frame")
    diffs = np.array(diffs)
    ids = np.cumsum(diffs >= cfg["scene_diff_threshold"]) + 1
    excluded = presenter_ranges(hits, fps, n, step, cfg)
    mask = np.ones(n, bool)
    for a, b in excluded:
        mask[a:b] = False
    edges = np.flatnonzero(np.diff(ids)) + 1
    bounds = np.unique([0, n, *edges, *np.flatnonzero(np.diff(mask) != 0) + 1])
    valid = [(int(a), int(b)) for a, b in zip(bounds, bounds[1:]) if mask[a]]
    return Scenes(diffs, ids, valid, excluded, channels)
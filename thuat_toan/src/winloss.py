from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

from .upscale import capture


@dataclass(frozen=True)
class Window:
    start: int
    end: int
    score: float
    vote: float
    margin: float
    label: str
    reason: str = "Phiếu mô hình và chuyển động"


@lru_cache(maxsize=None)
def model(path):
    if not Path(path).is_file():
        raise FileNotFoundError(path)
    return YOLO(path)


def predict(frames, cfg):
    net = model(cfg["model"])
    names = [net.names[i].lower().replace("_", " ") for i in (0, 1)]
    if not names[0].startswith("accident") or not names[1].startswith("no"):
        raise ValueError(f"Sai thứ tự lớp: {names}")
    for result in net.predict(frames, imgsz=cfg["imgsz"], conf=cfg["confidence"], verbose=False):
        if result.probs is not None:
            acc, normal = result.probs.data.tolist()[:2]
        else:
            boxes = result.boxes.data.cpu().numpy()
            acc, normal = (boxes[boxes[:, -1] == k, 4].max(initial=0.) for k in (0, 1))
        yield float(acc - normal)


def read_samples(path, needed, batch_size):
    if not needed:
        return
    with capture(path) as cap:
        cursor = 0
        for j in range(0, len(needed), batch_size):
            batch = needed[j:j + batch_size]
            frames = []
            for i in batch:
                while cursor < i:
                    cap.grab()
                    cursor += 1
                ok, frame = cap.read()
                if not ok:
                    raise ValueError(f"Thiếu frame {i}")
                frames.append(frame)
                cursor += 1
            yield batch, frames


def sample(path, indices, cfg, cache):
    for batch, frames in read_samples(path, sorted(indices - cache.keys()), cfg["batch"]):
        cache.update(zip(batch, predict(frames, cfg), strict=True))


def motion_signal(path, cfg):
    values = []
    prev = None
    with capture(path) as cap:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            gray = cv2.cvtColor(cv2.resize(frame, tuple(cfg["motion_size"])), cv2.COLOR_BGR2GRAY)
            diff = cv2.absdiff(prev if prev is not None else gray, gray)
            local = cv2.resize(diff, tuple(cfg["motion_grid"]), interpolation=cv2.INTER_AREA)
            values.append((diff.mean(), local.max()))
            prev = gray
    return np.asarray(values)


def score_window(margins, signal, scale, length, offset, cfg):
    vote = sum(d > 0 and d >= cfg["min_gap"] for d in margins) / len(margins)
    if vote == 0:
        return 0., vote
    global_peak, local_peak = signal.max(axis=0) if len(signal) else (0., 0.)
    w = cfg["weights"]
    aligned_vote = vote * (1 - cfg["edge_penalty"] * offset ** 2)
    score = (w["vote"] * aligned_vote + w["local"] * min(local_peak / scale, 1.)
             + w["global"] * min(global_peak / cfg["global_scale"], 1.) ** 2) / sum(w.values())
    if vote <= cfg["weak_vote_max"] and max(margins) < cfg["strong_margin"]:
        score *= cfg["weak_factor"]
    if length < cfg["short_scene_s"]:
        score *= cfg["short_factor"]
    return float(score), vote


def stop_score(signal, start, width, span, fps, c):
    end = start + width
    n = round(fps * c["context_s"])
    if n <= 0 or start-n < span[0] or end+n > span[1] or width < 2:
        return 0.
    before = np.median(signal[start-n:start, 0])
    after = np.median(signal[end:end+n, 0])
    if before < c["min_before"] or after > c["max_after"] or before < c["min_drop_ratio"] * after:
        return 0.
    motion = signal[start+1:end]
    peak = motion[:, 0].argmax()
    if motion[peak, 0] < c["min_peak"] or motion[:, 1].max() < c["min_local"]:
        return 0.
    offset = (peak + 1 - width / 2) / (width / 2)
    return float((1 - after/before) * (1 - c["edge_penalty"] * offset**2))


def motion_scales(scenes, signal, cfg):
    scales = np.full(len(signal), cfg["local_floor"], dtype=float)
    for a, b in scenes.valid:
        if b - a > 1:
            local = np.percentile(signal[a+1:b, 1], cfg["local_percentile"])
            scales[a:b] = max(cfg["local_floor"], local * cfg["local_scale"])
    return scales


def evaluate(path, fps, scenes, cfg, cache, signal, scale_floor=None):
    width = max(1, round(cfg["window_s"] * fps))
    step = max(1., cfg["step_s"] * fps)
    period = max(1., fps / cfg["frames_per_s"])
    schedule = []
    scales = motion_scales(scenes, signal, cfg)
    for a, b in scenes.valid:
        if b - a < width:
            continue
        scale = scales[a]
        if scale_floor is not None:
            scale = max(scale, scale_floor[a:b].max())
        picks = np.arange(a + period / 2, b, period).astype(int)
        starts = np.arange(a, b - width + 1, step).round().astype(int)
        for start in np.unique(np.append(starts[starts <= b - width], b - width)):
            lo, hi = np.searchsorted(picks, [start, start + width])
            ids = picks[lo:hi].tolist() or [int(start + width // 2)]
            motion = signal[start+1:start+width, 1]
            peak = start + 1 + int(motion.argmax()) if motion.size else start
            ideal = min(b - width, max(a, peak - width / 2))
            offset = (start - ideal) / (width / 2)
            schedule.append((int(start), ids, (a, b), scale, offset))
    sample(path, {i for _, ids, _, _, _ in schedule for i in ids}, cfg, cache)
    windows = []
    for start, ids, span, scale, offset in schedule:
        margins = [cache[i] for i in ids]
        seconds = (span[1] - span[0]) / fps
        score, vote = score_window(margins, signal[start+1:start+width], scale, seconds, offset, cfg)
        stop = stop_score(signal, start, width, span, fps, cfg["stop"]) if vote else 0.
        reason = "Chuyển động giảm đột ngột sau đỉnh" if stop > score else "Phiếu mô hình và chuyển động"
        score = max(score, stop)
        label = "WIN" if score >= cfg["threshold"] else "LOSS"
        windows.append(Window(start, start + width, score, vote, float(np.mean(margins)), label, reason))
    best = max((w for w in windows if w.label == "WIN"),
               key=lambda w: (w.score, w.margin), default=None)
    return windows, best

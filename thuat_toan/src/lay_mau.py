import math

import cv2

from .chuyen_dong import grayscale, residual_speed
from .video import capture


def accident_class(model):
    for index, name in model.names.items():
        if name.strip().casefold() == "accident":
            return index
    raise ValueError(f"Không có lớp Accident trong mô hình {model.names}")


def histogram(frame, cfg):
    small = cv2.resize(frame, tuple(cfg["scene_size"]))
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, cfg["scene_bins"], [0, 180, 0, 256])
    return cv2.normalize(hist, hist).flatten()


def infer(batch, model, acc_id, cfg):
    results = model.predict([frame for _, _, frame in batch], classes=[acc_id],
                            imgsz=cfg["imgsz"], conf=min(cfg["display_confidence"], cfg["confidence"]),
                            verbose=False)
    if len(results) != len(batch):
        raise RuntimeError("Thiếu kết quả suy luận")
    for (time, corr, _), result in zip(batch, results):
        yield time, corr, result.boxes.data.cpu().tolist()


def sample_rate(fps, cfg):
    return min(fps, max(1, math.floor(fps / cfg["fps_divisor"])))


def frames(path, cfg, cam, data):
    with capture(path) as cap:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or fps <= 0:
            fps = cfg["fallback_fps"]
        step = 1 / sample_rate(fps, cfg)
        previous, last, next_t = None, -1, 0.
        last_gray, last_t = None, 0.
        data.update(fps=fps, indices=[], flow=[])
        index = 0
        while cap.grab():
            t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if not math.isfinite(t) or t <= last or t < 0:
                t = max(index / fps, last + 1 / fps)
            last = t
            index += 1
            if t + 0.5 / fps < next_t:
                continue
            next_t = max(next_t + step, t + step / 2)
            ok, frame = cap.retrieve()
            if not ok:
                raise ValueError(f"Không giải mã được khung {index - 1}")
            hist = histogram(frame, cfg)
            corr = cv2.compareHist(previous, hist, cv2.HISTCMP_CORREL) if previous is not None else 1.
            previous = hist
            flow = None
            if cam == "dash":
                gray = grayscale(frame, cfg["flow"])
                if corr >= cfg["scene_correlation"]:
                    flow = residual_speed(last_gray, gray, t - last_t, cfg["flow"])
                last_gray, last_t = gray, t
            data["indices"].append(index - 1)
            data["flow"].append(flow)
            yield t, corr, frame
        if not index:
            raise ValueError("Không đọc được khung hình nào")
        data["duration"] = last + 1 / fps


def scan(path, model, acc_id, cfg, cam):
    data = dict(samples=[])
    batch = []
    for sample in frames(path, cfg, cam, data):
        batch.append(sample)
        if len(batch) >= cfg["batch"]:
            data["samples"].extend(infer(batch, model, acc_id, cfg))
            batch.clear()
    if batch:
        data["samples"].extend(infer(batch, model, acc_id, cfg))
    return data

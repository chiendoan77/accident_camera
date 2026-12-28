from dataclasses import replace
from math import dist, hypot, sqrt

import numpy as np

from .winloss import model, read_samples

NO_VEHICLE = "Thiếu bằng chứng phương tiện"


def detect_boxes(r, indices, cfg):
    c, tracker = cfg["traffic"], cfg["tracker"]
    missing = sorted(set(indices) - r.boxes.keys())
    if not missing:
        return
    net = model(tracker["detector_model"])
    classes = [c["person_class"], *tracker["classes"]]
    for ids, frames in read_samples(r.path, missing, tracker["batch"]):
        results = net.predict(frames, imgsz=tracker["imgsz"], classes=classes,
                              conf=c["confidence"], verbose=False)
        for i, result in zip(ids, results, strict=True):
            data = result.boxes.data.cpu().numpy().copy()
            data[:, [0, 2]] /= result.orig_shape[1]
            data[:, [1, 3]] /= result.orig_shape[0]
            r.boxes[i] = data.tolist()


def center(box):
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def pairs(boxes, c, pedestrians):
    for small in boxes:
        if small[4] < c["min_pair_confidence"]:
            continue
        if pedestrians and small[5] == c["person_class"]:
            partners = c["two_wheelers"] + c["large_vehicles"]
        elif not pedestrians and small[5] in c["two_wheelers"]:
            partners = c["large_vehicles"]
        else:
            continue
        for big in boxes:
            if big[5] not in partners or big[4] < c["min_pair_confidence"]:
                continue
            if big[5] in c["large_vehicles"] and (big[2]-big[0])*(big[3]-big[1]) < c["min_large_area"]:
                continue
            x, y = center(small)
            u, v = center(big)
            if pedestrians and hypot(x-u, y-v) < c["min_separation"]:
                continue
            gap = hypot(max(0, big[0]-small[2], small[0]-big[2]),
                        max(0, big[1]-small[3], small[1]-big[3]))
            yield small, big, gap


def match(box, boxes, dt, c):
    same = [p for p in boxes if p[5] == box[5] and p[4] >= c["min_pair_confidence"]]
    if not same:
        return None
    previous = min(same, key=lambda p: dist(center(p), center(box)))
    speed = c["person_travel_per_s"] if box[5] == c["person_class"] else c["max_travel_per_s"]
    if dist(center(previous), center(box)) > speed * dt:
        return None
    for k in (0, 1):
        a, b = previous[k+2]-previous[k], box[k+2]-box[k]
        if max(a, b) > min(a, b) * c["max_size_ratio"]:
            return None
    return previous


def approach(previous, current, dt, c):
    x, y, gap = current
    if gap > c["max_gap"]:
        return 0.
    a, b = match(x, previous, dt, c), match(y, previous, dt, c)
    if a is None or b is None:
        return 0.
    old_a, old_b = np.array(center(a)), np.array(center(b))
    new_a, new_b = np.array(center(x)), np.array(center(y))
    before, after = old_a-old_b, new_a-new_b
    # Khoảng cách nhỏ nhất trên đoạn nối hai vị trí tương đối.
    change = after - before
    norm = float(change @ change)
    if not norm:
        return 0.
    fraction = np.clip(-(before @ change) / norm, 0., 1.)
    closing = np.linalg.norm(before) - np.linalg.norm(before + fraction * change)
    if closing < c["min_approach"]:
        return 0.
    weights = c["pair_weights"]
    return float((weights["proximity"] * (1 - gap/c["max_gap"])
                  + weights["approach"] * min(1., closing/c["full_approach"])
                  + weights["confidence"] * np.mean([a[4], b[4], x[4], y[4]])) / sum(weights.values()))


def events(r, indices, cfg, pedestrians):
    c = cfg["traffic"]
    detect_boxes(r, indices, cfg)
    peaks = {}
    for first, last in r.scenes.valid:
        history = []
        for i in indices[(indices >= first) & (indices < last)]:
            history = [(j, p) for j, p in history if (i-j)/r.fps <= c["max_history_s"]]
            now = list(pairs(r.boxes[i], c, pedestrians))
            score = max((approach(p, q, (i-j)/r.fps, c) for j, p in history
                         if (i-j)/r.fps >= c["min_history_s"] for q in now), default=0.)
            if score:
                peaks[int(i)] = score
            history.append((i, r.boxes[i]))
    return peaks


def apply_peaks(r, peaks, cfg, reason, min_vote=0., support=0.):
    if not peaks:
        return
    threshold = cfg["winloss"]["threshold"]
    penalty = cfg["traffic"]["edge_penalty"]
    for k, w in enumerate(r.windows):
        if w.vote < min_vote:
            continue
        half = (w.end - w.start)/2
        score = max(((v + (1-v)*support*w.vote) * (1-penalty*((i-w.start-half)/half)**2)
                     for i, v in peaks.items() if w.start <= i < w.end), default=0.)
        if score > w.score:
            r.windows[k] = replace(w, score=float(score), label="WIN" if score >= threshold else "LOSS",
                                   reason=reason)
    r.best = max((w for w in r.windows if w.label == "WIN"),
                 key=lambda w: (w.score, w.margin), default=None)


def check_boundary(r, cfg, indices, median):
    c, best = cfg["traffic"], r.best
    edge = c["boundary"]
    margin = round(r.fps * edge["margin_s"])
    a, b = next(span for span in r.scenes.valid if span[0] <= best.start < span[1])
    if best.start < margin and median <= c["verify_median_motion"]:
        nearby = indices[(indices >= a) & (indices < min(b, best.end + round(r.fps*cfg["after_s"])))]
        vehicles = dict(c, large_vehicles=[*c["large_vehicles"], edge["car_class"]],
                        min_large_area=edge["min_car_area"])
        peaks = events(r, nearby, dict(cfg, traffic=vehicles), False)
        apply_peaks(r, peaks, cfg, "Xe hai bánh tiến sát ô tô, có phiếu mô hình hỗ trợ",
                    c["sustained_vote"], edge["vote_support"])
    elif len(r.signal)-best.end < margin and median >= edge["min_median_motion"]:
        # Khi máy quay lia mạnh ở cuối, kiểm tra đỉnh ngay trước chuỗi phiếu dương.
        first = max(a+1, best.start-round(cfg["lookback_s"] * r.fps))
        if first >= best.start:
            return
        motion = r.signal[:, 0]
        i = first + int(motion[first:best.start].argmax())
        ratio = motion[i] / max(median, motion[best.start:best.end].max())
        delay = round(edge["max_vote_delay_s"] * r.fps)
        support = max((w.vote for w in r.windows if i <= w.start <= i+delay and w.end <= b), default=0.)
        if ratio >= edge["min_peak_ratio"] and support >= c["sustained_vote"]:
            nearby = indices[(indices >= max(a, i-margin)) & (indices < min(b, i+margin))]
            if len(vehicle_frames(r, nearby, cfg)) >= c["min_vehicle_samples"]:
                apply_peaks(r, {i: sqrt(min(1., ratio)*support)}, cfg,
                            "Đỉnh chuyển động có xe trước chuỗi phiếu dương, cần kiểm tra rung máy")


def vehicle_frames(r, indices, cfg):
    detect_boxes(r, indices, cfg)
    return [i for i in indices if any(b[5] in cfg["tracker"]["classes"]
            and b[4] >= cfg["traffic"]["min_vehicle_confidence"] for b in r.boxes[i])]


def refine(r, cfg):
    c = cfg["traffic"]
    if not c["enabled"] or not r.windows:
        return
    median = np.median(r.signal[:, 0])
    step = max(1., r.fps/c["samples_per_s"])
    indices = np.arange(0, len(r.signal), step).round().astype(int)
    indices = indices[indices < len(r.signal)]
    if r.best and median <= c["verify_median_motion"]:
        pad = round(c["verify_context_s"] * r.fps)
        active = {i for w in r.windows if w.label == "WIN"
                  for i in indices[(indices >= w.start-pad) & (indices < w.end+pad)]}
        vehicles = vehicle_frames(r, active, cfg)
        for k, w in enumerate(r.windows):
            if w.label == "WIN" and sum(w.start-pad <= i < w.end+pad for i in vehicles) < c["min_vehicle_samples"]:
                r.windows[k] = replace(w, score=0., label="LOSS", reason=NO_VEHICLE)
        r.best = max((w for w in r.windows if w.label == "WIN"),
                     key=lambda w: (w.score, w.margin), default=None)
    if r.best:
        check_boundary(r, cfg, indices, median)
        return
    mean_vote = np.mean([w.vote for w in r.windows])
    pedestrians = mean_vote >= c["sustained_vote"]
    if mean_vote and not pedestrians:
        return
    peaks = events(r, indices, cfg, pedestrians)
    kind = "Người và xe" if pedestrians else "Xe hai bánh và xe lớn"
    apply_peaks(r, peaks, cfg, kind + " tiến sát nhau trên ảnh, cần xác minh",
                c["sustained_vote"] if pedestrians else 0.)

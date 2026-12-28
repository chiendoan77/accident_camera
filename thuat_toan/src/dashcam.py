import cv2
import numpy as np

from .upscale import capture


def read_buffer(path, first, last, size, stride=1):
    with capture(path) as cap:
        cap.set(cv2.CAP_PROP_POS_FRAMES, first)
        frames = []
        for i in range(first, last):
            if (i-first) % stride:
                cap.grab()
                continue
            ok, f = cap.read()
            if not ok:
                raise ValueError(f"Thiếu frame {i}")
            if size:
                f = cv2.resize(f, tuple(size), interpolation=cv2.INTER_AREA)
            frames.append((i, f))
    return frames


def vectors(prev, cur, cfg):
    p = cv2.goodFeaturesToTrack(prev, cfg["corners"], cfg["quality"], cfg["min_distance"])
    if p is None:
        return None
    q, status, _ = cv2.calcOpticalFlowPyrLK(prev, cur, p, None)
    h, w = prev.shape
    x, y = q.reshape(-1, 2).T
    ok = (status.ravel() == 1) & (x >= 0) & (y >= 0) & (x < w) & (y < h)
    if ok.sum() < cfg["min_points"]:
        return None
    return p[ok, 0], q[ok, 0]


def classify(frames, cfg):
    c = cfg["camera"]
    features = []
    prev = None
    for _, frame in frames:
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape
        hood = round(h * (1 - c["hood_region_ratio"]))
        if prev is not None:
            pair = vectors(prev[:hood], gray[:hood], cfg["flow"])
            if pair is not None:
                p, q = pair
                dx, dy = np.abs(q - p).T
                active = np.hypot(dx, dy) > c["move_px"]
                moving = float(active.mean() > c["moving_fraction"])
                uniform = False
                if moving:
                    matrix, mask = cv2.estimateAffinePartial2D(
                        p, q, method=cv2.RANSAC, ransacReprojThreshold=cfg["flow"]["ransac_px"])
                    uniform = matrix is not None and mask.mean() >= c["affine_inliers"]
                horizontal = np.mean(dx[active] > c["horizontal_ratio"] * dy[active]) if active.any() else 0.
                top = hsv[:round(h * c["sky_region"])]
                blue = cv2.inRange(top, tuple(c["sky_blue_min"]), tuple(c["sky_blue_max"]))
                cloud = (top[:, :, 1] <= c["cloud_sat"]) & (top[:, :, 2] >= c["cloud_value"])
                sky = np.mean((blue > 0) | cloud) > c["sky_ratio_max_cctv"]
                a, b, l, r = c["road_region"]
                _, s, v = cv2.split(hsv[round(a*h):round(b*h), round(l*w):round(r*w)])
                low, high = c["road_value"]
                road = np.mean((s <= c["road_sat"]) & (v >= low) & (v <= high)) >= c["road_min_ratio"]
                stable = hood < h and cv2.absdiff(prev[hood:], gray[hood:]).mean() <= c["hood_max_diff"]
                dark = gray[:len(top)].mean() < c["dark_value"]
                bias = abs(np.sign(q[active, 0] - p[active, 0]).mean()) if moving else None
                features.append(dict(moving=moving, still=1-moving, horizontal=horizontal, uniform=uniform,
                                     sky=float(sky), no_sky=float(not sky), road=float(road), bias=bias,
                                     dark_hood=dark and stable and moving,
                                     hood=float(stable) * moving))
        prev = gray

    biases = [f["bias"] for f in features if f["bias"] is not None]
    if biases and np.mean(biases) <= c["max_direction_bias"]:
        for f in features:
            if f["dark_hood"]:
                f["no_sky"] = 0.
    if features and np.mean([f["uniform"] for f in features]) >= c["uniform_motion_fraction"]:
        for f in features:
            if f["uniform"]:
                f.update(moving=0., still=1., hood=0., sky=0., horizontal=0.)

    def score(weights):
        if not features:
            return 0.
        return float(np.mean([sum(v * f[k] for k, v in weights.items()) for f in features]) / sum(weights.values()))

    dash = score(c["weights_dash"])
    cctv = score(c["weights_cctv"])
    kind = "dash_cam" if dash > cctv else "cctv"
    if len(features) < c["min_samples"] or abs(dash - cctv) < c["min_score_gap"]:
        kind = "unknown"
    if c["force_type"] != "auto":
        kind = c["force_type"]
    support = {"dash_cam": dash, "cctv": cctv, "unknown": max(dash, cctv)}[kind]
    return kind, support, dash, cctv


def analyze(frames, cfg):
    c = cfg["flow"]
    flow = {}
    prev = None
    for i, frame in reversed(frames):
        y = round(len(frame) * (1 - cfg["camera"]["hood_region_ratio"]))
        gray = cv2.cvtColor(frame[:y], cv2.COLOR_BGR2GRAY)
        pair = vectors(prev, gray, c) if prev is not None else None
        prev = gray
        if pair is None:
            continue
        p, q = pair
        matrix, _ = cv2.estimateAffine2D(p, q, method=cv2.RANSAC, ransacReprojThreshold=c["ransac_px"])
        if matrix is None:
            continue
        residual = np.linalg.norm(q - (p @ matrix[:, :2].T + matrix[:, 2]), axis=1)
        outliers = residual >= c["residual_px"]
        mag = float(np.percentile(residual, c["percentile"]))
        x = y = ""
        if outliers.sum() >= c["min_outliers"]:
            pts = q[outliers]
            cells = (pts // c["cell_px"]).astype(int)
            _, groups, counts = np.unique(cells, axis=0, return_inverse=True, return_counts=True)
            if max(counts) >= c["min_outliers"]:
                group = groups.reshape(-1) == np.argmax(counts)
                x, y = np.mean(pts[group], axis=0).tolist()
        flow[i] = (mag, x, y)
    if flow:
        magnitudes = np.asarray([m for m, _, _ in flow.values()])
        median = np.median(magnitudes)
        floor = median + c["peak_mad"] * np.median(np.abs(magnitudes - median))
        for i, (mag, _, _) in flow.items():
            if mag <= floor:
                flow[i] = (mag, "", "")
    return flow

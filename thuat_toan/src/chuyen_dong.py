import cv2
import numpy as np


def grayscale(frame, cfg):
    h, w = frame.shape[:2]
    road = frame[:round(h * (1 - cfg["hood_ratio"]))]
    small = cv2.resize(road, (cfg["width"], round(road.shape[0] * cfg["width"] / w)),
                       interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)


def residual_speed(previous, current, dt, cfg):
    if previous is None or previous.shape != current.shape or dt <= 0:
        return None
    points = cv2.goodFeaturesToTrack(previous, cfg["corners"], cfg["quality"], cfg["min_distance"])
    if points is None:
        return None
    moved, status, _ = cv2.calcOpticalFlowPyrLK(
        previous, current, points, None, winSize=(cfg["window"],) * 2, maxLevel=cfg["levels"])
    if moved is None or not status.any():
        return None
    delta = (moved - points).reshape(-1, 2)[status.ravel() == 1]
    delta -= np.median(delta, axis=0)
    speed = np.linalg.norm(delta, axis=1) / dt * 100 / cfg["width"]
    return float(np.percentile(speed, cfg["percentile"]))

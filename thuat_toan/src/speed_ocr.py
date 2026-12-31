import re

import cv2


def parse_speed(text, max_kmh):
    text = "".join(text.upper().split()).replace(",", ".")
    match = re.fullmatch(r"([0-9O]{1,3}(?:\.[0-9])?)(KM/?H|KPH|MPH)", text)
    if not match:
        return None
    value = float(match[1].replace("O", "0"))
    miles = match[2] == "MPH"
    kmh = value * 1.609344 if miles else value
    if kmh > max_kmh:
        return None
    return f"{value:g} mph = {kmh:.1f} km/h" if miles else f"{value:g} km/h"


def select_region(frame):
    title = "Select speed + unit, then press Enter"
    try:
        x, y, w, h = cv2.selectROI(title, frame, fromCenter=False)
    finally:
        cv2.destroyWindow(title)
    if not w or not h:
        raise SystemExit("Đã hủy chọn vùng tốc độ.")
    height, width = frame.shape[:2]
    return x / width, y / height, (x + w) / width, (y + h) / height


class SpeedReader:
    def __init__(self, cfg, fps, region=None):
        from rapidocr_onnxruntime import RapidOCR

        self.recognize = RapidOCR(use_text_det=False, use_angle_cls=False).text_recognizer
        self.cfg = cfg
        self.regions = [region] if region else list(cfg["regions"])
        self.step = max(1, round(cfg["step_s"] * fps))
        self.label = None

    def read(self, frame):
        h, w = frame.shape[:2]
        for i, (left, top, right, bottom) in enumerate(self.regions):
            crop = frame[round(h*top):round(h*bottom), round(w*left):round(w*right)]
            if not crop.size:
                continue
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            contrast = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX)
            inverted = cv2.cvtColor(255 - contrast, cv2.COLOR_GRAY2BGR)
            readings, _ = self.recognize([crop, inverted])
            labels = {parse_speed(text, self.cfg["max_kmh"]) for text, score in readings
                      if score >= self.cfg["min_confidence"]}
            labels.discard(None)
            if len(labels) == 1:
                self.regions.insert(0, self.regions.pop(i))
                return labels.pop()
        return None

    def update(self, frame, index):
        if index % self.step == 0:
            self.label = self.read(frame)
        return self.label or "-- km/h"


def show_speed(frame, label):
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = frame.shape[0] / 900
    thickness = max(1, round(scale * 2))
    (width, height), base = cv2.getTextSize(label, font, scale, thickness)
    x, y = round(frame.shape[1] * 0.02), round(frame.shape[0] * 0.12)
    cv2.rectangle(frame, (x-base, y-height-base), (x+width+base, y+base), (0, 0, 0), -1)
    cv2.putText(frame, label, (x, y), font, scale, (0, 225, 255), thickness, cv2.LINE_AA)

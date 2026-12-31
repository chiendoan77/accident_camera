from collections import deque
from math import ceil

import numpy as np

from .lay_mau import sample_rate


class Accident2s:
    def __init__(self, fps, cfg):
        self.rate = sample_rate(fps, cfg)
        self.window = cfg["window_s"]
        self.required = cfg["min_consecutive"]
        self.threshold = np.float32(cfg["confidence"])
        self.max_gap = 1 / self.rate + 1 / fps
        self.streak = deque(maxlen=ceil(self.window * self.rate))
        self.current = None
        self.events = []

    def update(self, t, score):
        if self.streak and t - self.streak[-1][0] > self.max_gap:
            self.streak.clear()
            self.current = None
        while self.streak and round(t - self.streak[0][0], 9) >= self.window:
            self.streak.popleft()
        if score is None or np.float32(score) < self.threshold:
            self.streak.clear()
        else:
            self.streak.append((t, score))

        if len(self.streak) < self.required:
            self.current = None
        elif self.current is None:
            self.current = dict(start=self.streak[0][0], time=t, last=t, level="xac_nhan",
                                conf=max(value for _, value in self.streak))
            self.events.append(self.current)
        else:
            self.current["last"] = t
            self.current["conf"] = max(self.current["conf"], score)
        return len(self.streak)

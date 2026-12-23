"""Quản lý báo động: khoá 30s, chống báo trùng, lưu cảnh tai nạn.

Mỗi video dùng một đối tượng Alarm riêng.
"""
from pathlib import Path

import cv2
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from thuattoan.config import apply
from thuattoan.report.report import to_h264

FREEZE_S = 30.0      # sau khi báo động, không xét báo mới trong khoảng này
SAME_IOU = 0.3       # box mới đè lên box cũ từ mức này là cùng một chỗ
STILL_CORR = 0.7     # vùng ảnh trong box cũ còn giống từ mức này là vật chưa di chuyển
CLIP_BEFORE_S, CLIP_AFTER_S = 5.0, 3.0   # trước / sau cửa sổ bước 1
apply("alarm", globals())


def _iou(a, b):
    w = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    union = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - w*h
    return w * h / union if union > 0 else 0.0


def _crop(frame, box):
    x0, y0, x1, y1 = (int(v) for v in box)
    g = cv2.cvtColor(frame[max(0, y0):y1, max(0, x0):x1], cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (64, 64))


def _frame_at(video_path, t):
    cap = cv2.VideoCapture(str(video_path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, min(total - 1, int(round(t * fps)))))
    ok, frame = cap.read()
    cap.release()
    return frame if ok else None


class Alarm:
    def __init__(self, video_path, out_dir):
        self.video = Path(video_path)
        self.out_dir = Path(out_dir)
        self.records = []                # [{"time", "box", "crop", "clip"}]

    def frozen(self, t):
        return bool(self.records) and t < self.records[-1]["time"] + FREEZE_S

    def is_duplicate(self, t, box, frame):
        """Cùng vị trí với báo động cũ VÀ vật ở đó vẫn chưa di chuyển."""
        if box is None or frame is None:
            return False                 # dashcam không có box: chỉ dùng khoá 30s
        for r in self.records:
            if r["box"] is None or _iou(box, r["box"]) < SAME_IOU:
                continue
            a, b = r["crop"], _crop(frame, r["box"])
            if a.std() < 1 or b.std() < 1:
                continue
            if cv2.matchTemplate(b, a, cv2.TM_CCOEFF_NORMED)[0, 0] >= STILL_CORR:
                return True
        return False

    def report(self, t, box=None, series=None, window=None):
        # window = (đầu, cuối) cửa sổ bước 1, dùng để cắt clip
        """Trả về "new" | "frozen" | "duplicate"; "new" thì lưu ảnh, clip, biểu đồ."""
        if self.frozen(t):
            return "frozen"
        frame = _frame_at(self.video, t)
        if self.is_duplicate(t, box, frame):
            return "duplicate"
        record = {"time": t, "window": window or (t, t), "box": box, "clip": None,
                  "crop": _crop(frame, box) if box is not None and frame is not None else None}
        self.records.append(record)
        record["clip"] = self._save_evidence(t, box, frame, series, record["window"])
        return "new"

    def _save_evidence(self, t, box, frame, series, window):
        self.out_dir.mkdir(parents=True, exist_ok=True)
        base = self.out_dir / f"{self.video.stem}_{t:.1f}s"
        label = f"{self.video.name} | ACCIDENT {t:.1f}s"

        def draw(img):
            if box is not None:
                x0, y0, x1, y1 = (int(v) for v in box)
                cv2.rectangle(img, (x0, y0), (x1, y1), (0, 0, 255), 2)
            cv2.rectangle(img, (0, 0), (img.shape[1], 26), (0, 0, 255), -1)
            cv2.putText(img, label, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, .5, (255, 255, 255), 1)
            return img

        if frame is not None:
            # imencode + write_bytes để đường dẫn tiếng Việt vẫn ghi được trên Windows
            Path(f"{base}.jpg").write_bytes(cv2.imencode(".jpg", draw(frame.copy()))[1].tobytes())

        cap = cv2.VideoCapture(str(self.video))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25
        size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        first = max(0, int(round((window[0] - CLIP_BEFORE_S) * fps)))
        cap.set(cv2.CAP_PROP_POS_FRAMES, first)
        clip = Path(f"{base}.mp4")
        tmp = Path(f"{base}_tmp.mp4")
        out = cv2.VideoWriter(str(tmp), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
        for i in range(first, int(round((window[1] + CLIP_AFTER_S) * fps))):
            ok, img = cap.read()
            if not ok:
                break
            # box chỉ vẽ quanh thời điểm va chạm, tránh khoanh nhầm lúc xe còn ở chỗ khác
            if abs(i / fps - t) <= 1.0:
                draw(img)
            else:
                cv2.putText(img, label, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, .5, (0, 0, 255), 1)
            out.write(img)
        cap.release()
        out.release()
        to_h264(tmp, clip)

        if series:                       # biến thiên tốc độ của xe bị báo
            x, y = np.array(series).T
            fig, ax = plt.subplots(figsize=(10, 3.5))
            ax.plot(x, y, marker=".", lw=1)
            ax.axvline(t, color="red", ls="--", label="va chạm")
            ax.set(title=label, xlabel="thời gian (s)", ylabel="km/h (ước lượng)")
            ax.legend()
            fig.tight_layout()
            fig.savefig(f"{base}_speed.png", dpi=130)
            plt.close(fig)
        return clip
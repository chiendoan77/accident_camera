"""Bỏ phiếu thắng/thua theo cửa sổ 3 giây; chỉ khi "accident" thắng mới xét cctvORdash.

Mỗi giây lấy FRAMES_PER_S khung cách đều -> tối đa WINDOW_S * FRAMES_PER_S khung / cửa sổ.
  accident    : class 0 thắng >= WIN_RATIO số khung
  no_accident : class 1 thắng >= WIN_RATIO số khung
  unknow      : còn lại (bằng nhau, quá sát, không ai đủ tỉ lệ)
Chỉnh trong config.yaml (mục win_loss) hoặc --frames-per-s.

Chạy từ thư mục gốc dự án:
    python -m thuattoan.win_loss.win_loss video_inputt/v1.mp4 --model best.pt
"""
import argparse
import csv
import math
from pathlib import Path

import cv2

from thuattoan.cctvORdash.cctvORdash import HANDLERS, classify_segment
from thuattoan.config import apply
from thuattoan.histogram.histogram import detect_cuts, video_scores

WINDOW_S = 3
FRAMES_PER_S = 3
WIN_RATIO = 0.70
MIN_GAP = 0.10       # 1 khung: hai độ tin cậy chênh dưới mức này thì không tính bên nào thắng
MIN_FRAMES = 6       # đoạn cuối video quá ngắn (ít khung hơn) -> unknow
ACCIDENT, NO_ACCIDENT = 0, 1
apply("win_loss", globals())


def check_classes(names):
    """Báo lỗi nếu model không theo thứ tự 0 = accident, 1 = no accident."""
    acc, no_acc = (str(names.get(i, "")).strip().lower() for i in (ACCIDENT, NO_ACCIDENT))
    if "accident" not in acc or acc.startswith("no") or not no_acc.startswith("no"):
        raise ValueError(f"Sai lớp của model: {names} (cần 0 = accident, 1 = no accident)")


# ---------- Chấm 1 khung ----------
def frame_scores(model, frame):
    """(độ tin cậy accident, độ tin cậy no_accident); hỗ trợ YOLO classify và detect."""
    r = model(frame, verbose=False)[0]
    if r.probs is not None:                              # model phân loại
        p = r.probs.data.tolist()
        return p[ACCIDENT], p[NO_ACCIDENT]
    best = {ACCIDENT: 0.0, NO_ACCIDENT: 0.0}             # model phát hiện: lấy box cao nhất
    for cls, conf in zip(r.boxes.cls.tolist(), r.boxes.conf.tolist()):
        if int(cls) in best:
            best[int(cls)] = max(best[int(cls)], conf)
    return best[ACCIDENT], best[NO_ACCIDENT]


def frame_vote(acc, no_acc):
    if abs(acc - no_acc) < MIN_GAP:
        return "unknow"
    return "accident" if acc > no_acc else "no_accident"


# ---------- Quyết định cho 1 cửa sổ ----------
def window_frames():
    """Số khung lấy mẫu trong 1 cửa sổ đầy đủ."""
    return max(1, int(round(WINDOW_S * FRAMES_PER_S)))


def decide(votes):
    # lấy ít khung/giây thì ngưỡng tối thiểu cũng hạ theo (không quá nửa cửa sổ)
    if len(votes) < min(MIN_FRAMES, math.ceil(window_frames() / 2)):
        return "unknow"
    for label in ("accident", "no_accident"):
        if votes.count(label) / len(votes) >= WIN_RATIO:
            return label
    return "unknow"


def judge_frames(model, frames):
    """Đưa vào các khung của 1 cửa sổ, trả về (nhãn, danh sách phiếu). Dùng được ở nơi khác."""
    votes = [frame_vote(*frame_scores(model, f)) for f in frames]
    return decide(votes), votes


# ---------- Cả video ----------
def iter_windows(video_path):
    """Sinh (start, end, fps, frames) cho từng cửa sổ 3 giây, không chồng nhau."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise FileNotFoundError(f"Không mở được video: {video_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    size = int(round(WINDOW_S * fps))
    n = window_frames()
    picks = {int((i + 0.5) * size / n) for i in range(n)}   # vị trí lấy mẫu trong cửa sổ
    start, idx, frames = 0, 0, []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx - start in picks:
            frames.append(frame)
        idx += 1
        if idx - start == size:
            yield start, idx, fps, frames
            start, frames = idx, []
    cap.release()
    if idx > start:
        yield start, idx, fps, frames


def find_scene(video_path, start, end, fps):
    """Tách màu (histogram) quanh cửa sổ [start, end); trả về cảnh chiếm nhiều khung nhất của cửa sổ."""
    first = max(0, start - int(round(WINDOW_S * fps)))
    scores, _ = video_scores(video_path, first, end + int(round(3 * fps)))   # 3s sau: CCTV cần xét
    cuts, _ = detect_cuts(scores, fps)
    bounds = [first, *(first + c for c in cuts), first + len(scores)]
    return max(zip(bounds, bounds[1:]), key=lambda s: min(s[1], end) - max(s[0], start))


def run(video_path, model, alarm=None):
    """Trả về danh sách dòng kết quả; alarm (nếu có) nhận các tai nạn đã xác nhận."""
    rows = []
    for start, end, fps, frames in iter_windows(video_path):
        scores = [frame_scores(model, f) for f in frames]
        votes = [frame_vote(*s) for s in scores]
        label = decide(votes)
        step = (WINDOW_S * fps) / window_frames()          # khoảng cách giữa 2 khung mẫu
        series = [((start + int((i + 0.5) * step)) / fps, *s) for i, s in enumerate(scores)]
        camera, confirmed, position, state = "", "", "", ""
        print(f"{start / fps:6.2f}-{end / fps:6.2f}s  accident {votes.count('accident')}/{len(votes)}"
              f"  no_accident {votes.count('no_accident')}/{len(votes)}  -> {label}")
        if label == "accident" and alarm and alarm.frozen(end / fps):
            state = "frozen"                     # đang khoá sau báo động: không xét lại
        elif label == "accident":                # chỉ kích hoạt khi accident thắng
            scene = find_scene(video_path, start, end, fps)
            first, last = max(start, scene[0]), min(end, scene[1])
            camera, _ = classify_segment(video_path, first, last, fps)
            out = HANDLERS[camera](video_path, first, last, scene)  # last = mốc xác nhận accident
            if isinstance(out, dict):                    # cctv trả thêm vị trí va chạm
                confirmed, position = out["accident"], out["position"] or ""
            else:
                confirmed = "" if out is None else out
            if alarm and confirmed is True:
                t, box = last / fps, None
                if isinstance(out, dict) and out["events"]:      # cctv: mốc và box va chạm
                    t, box = out["events"][0]["time"], out["events"][0]["box"]
                state = alarm.report(t, box, window=(start / fps, end / fps))
        rows.append({"start_s": round(start / fps, 2), "end_s": round(end / fps, 2),
                     "frames": len(votes), "accident": votes.count("accident"),
                     "no_accident": votes.count("no_accident"), "result": label, "camera": camera, "confirmed": confirmed, "position": position,
                     "alarm": state, "series": series})
    return rows


def save_csv(path, rows):
    if not rows:
        return
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        fields = [k for k in rows[0] if k != "series"]     # series chỉ dùng để vẽ biểu đồ
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    from ultralytics import YOLO

    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--model", default="best.pt")
    ap.add_argument("--frames-per-s", type=int, default=FRAMES_PER_S, help="số khung lấy mỗi giây")
    args = ap.parse_args()
    if args.frames_per_s < 1:
        ap.error("--frames-per-s phải >= 1")
    FRAMES_PER_S = args.frames_per_s

    model = YOLO(args.model)
    print("Lớp của model:", model.names)
    check_classes(model.names)
    rows = run(args.video, model)
    save_csv(Path("runs/win_loss") / f"{Path(args.video).stem}.csv", rows)
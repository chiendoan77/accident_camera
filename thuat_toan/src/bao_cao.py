import csv
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

from .bieu_do import draw
from .video import ffmpeg

SUMMARY = ["video", "ket_luan", "giay_bao", "conf_cao_nhat", "so_clip"]
REVIEW = ["clip", "tu_giay", "den_giay", "muc", "conf_cao_nhat", "duyet"]
SAMPLE = ["frame", "time_s", "accident_conf", "canh_bao"]
LABELS = ["video", "camera", "thoi_luong_s", "giay_tai_nan", "moc_tham_khao_s", "ghi_chu"]
CONFIRMED = "PHÁT HIỆN TAI NẠN"
SUSPECTED = "NGHI NGỜ"
NEGATIVE = "KHÔNG PHÁT HIỆN"
ERROR = "LỖI VIDEO"


def write_csv(path, header, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def read_reviews(path):
    return [row for row in read_csv(path) if row["clip"]]


def component(name):
    if not name or name in (".", "..") or Path(name).name != name:
        raise ValueError(f"Tên đầu ra không hợp lệ {name!r}")
    return name


def video_folder(video, cfg):
    return component(cfg["video_folder"].format(stem=Path(video).stem, video=video))


def review_name(video, cfg):
    return component(cfg["review"].format(name=video.replace(".", "_")))


def sample_rows(timeline, cam, events, reviews):
    alarms = defaultdict(list)
    for event in events:
        alarms[event["time"]].append(event["level"])
    pending = iter(reviews)
    review = next(pending, None)
    for sample in timeline:
        t = sample["time"]
        row = [sample["frame"], f"{t:.6f}", f"{sample['score']:.6f}", "; ".join(alarms[t])]
        if cam == "dash":
            row.append("" if sample["flow"] is None else f"{sample['flow']:.6f}")
        else:
            row.extend([len(sample["ids"]), "; ".join(map(str, sample["ids"]))])
        if review and round(t, 3) >= float(review[1]):
            yield row + review
            review = next(pending, None)
        else:
            yield row + [""] * len(REVIEW)
    if review:
        raise ValueError("Không có mẫu cho đoạn cần duyệt.")


def write_analysis(folder, video, cam, timeline, events, reviews, cfg):
    table = folder / review_name(video, cfg)
    chart = folder / component(cfg["chart"].format(name=video.replace(".", "_")))
    if chart == table or chart.suffix.lower() != ".png":
        raise ValueError("Tên biểu đồ phải có đuôi PNG riêng.")
    extra = ["flow_pct_s"] if cam == "dash" else ["track_count", "track_ids"]
    draw(chart, video, cam, timeline, events, cfg)
    write_csv(table, SAMPLE + extra + REVIEW, sample_rows(timeline, cam, events, reviews))


def export(path, out, clips, events, cfg, cam, timeline):
    name = path.name.replace(".", "_")
    folder = out / video_folder(path.name, cfg)
    if folder.resolve() != out.resolve() / folder.name:
        raise ValueError("Thư mục video không hợp lệ")
    folder.mkdir(parents=True, exist_ok=True)
    review = review_name(path.name, cfg)
    chart = component(cfg["chart"].format(name=name))
    rows = []
    # Tạo thư mục thường để tệp kế thừa quyền của thư mục video trên Windows.
    with ExitStack() as cleanup:
        tmp = folder / uuid4().hex
        tmp.mkdir()
        cleanup.callback(tmp.rmdir)
        for i, clip in enumerate(clips, 1):
            filename = component(cfg["clip"].format(name=name, index=i, level=clip["level"]))
            target = tmp / filename
            if target == tmp / review or target.exists():
                raise ValueError("Tên clip không hợp lệ hoặc bị trùng")
            cleanup.callback(target.unlink, missing_ok=True)
            start, end = clip["start"], clip["end"]
            ffmpeg("-ss", start, "-i", path, "-t", end - start, "-map", "0:v:0", "-map", "0:a:0?",
                   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", target)
            rows.append([filename, f"{start:.3f}", f"{end:.3f}", clip["level"], f"{clip['conf']:.3f}", ""])
        cleanup.callback((tmp / review).unlink, missing_ok=True)
        cleanup.callback((tmp / chart).unlink, missing_ok=True)
        write_analysis(tmp, path.name, cam, timeline, events, rows, cfg)
        for row in rows:
            (tmp / row[0]).replace(folder / row[0])
        (tmp / chart).replace(folder / chart)
        (tmp / review).replace(folder / review)
    verdict = SUSPECTED if clips else NEGATIVE
    if any(clip["level"] == "xac_nhan" for clip in clips):
        verdict = CONFIRMED
    times = "; ".join(f"{t:.3f}" for t in sorted(e["time"] for e in events))
    peak = max((clip["conf"] for clip in clips), default=None)
    return [path.name, verdict, times, f"{peak:.3f}" if peak is not None else "", len(clips)]


def update_labels(out, records, cfg):
    path = out / cfg["labels"]
    old = {r["video"]: r for r in read_csv(path)} if path.exists() else {}
    for video, camera, duration in records:
        row = old.setdefault(video, {"video": video, "giay_tai_nan": ""})
        row["camera"] = camera
        if duration is not None:
            row["thoi_luong_s"] = f"{duration:.3f}"
    write_csv(path, LABELS, [[row.get(k, "") for k in LABELS] for row in old.values()])


def seconds(text):
    return [float(v.strip().replace(",", ".")) for v in text.split(";") if v.strip()]


def evaluate(out, cfg, camera=None):
    labels = {row["video"]: row for row in read_csv(out / cfg["labels"])}
    summary = read_csv(out / cfg["summary"])
    metrics = {}
    for cam in [camera] if camera else cfg["cameras"]:
        videos = positives = 0
        missed = []
        total = covered = wrong = reviewed = 0
        duration = 0.
        delays = []
        for result in summary:
            video = result["video"]
            label = labels[video]
            if label["camera"] != cam or result["ket_luan"] == ERROR:
                continue
            videos += 1
            review = review_name(video, cfg)
            table = out / video_folder(video, cfg) / review
            rows = read_reviews(table if table.exists() else out / review)
            truth = label["giay_tai_nan"].strip()
            if (rows or truth) and all(row["duyet"].strip().lower() in ("dung", "sai") for row in rows):
                duration += float(label["thoi_luong_s"])
                reviewed += 1
                wrong += sum(row["duyet"].strip().lower() == "sai" for row in rows)
            if not truth or truth == "-":
                continue
            positives += 1
            alarms = seconds(result["giay_bao"])
            for t in seconds(truth):
                if not 0 <= t < float(label["thoi_luong_s"]):
                    raise ValueError(f"Mốc ngoài thời lượng video {video} ({t}s)")
                total += 1
                for row in rows:
                    start, end = float(row["tu_giay"]), float(row["den_giay"])
                    if start <= t < end:
                        covered += 1
                        candidates = [a for a in alarms if start <= a < end]
                        if candidates:
                            delays.append((video, t, min(candidates, key=lambda a: abs(a-t))-t))
                        break
                else:
                    missed.append((video, t))
        print(f"{cam} • {videos} video đã xử lý, {positives} video có mốc tai nạn đã xác minh.")
        if missed:
            print(f"{len({v for v, _ in missed})} video có ít nhất một mốc bị bỏ sót.")
            for video, t in missed:
                print(f"Không có clip bao phủ {video} tại {t:.3f}s.")
        print(cam, f"Có clip bao phủ {covered}/{total} vụ ({covered/total:.1%})" if total
              else "Chưa có mốc tai nạn đã kiểm chứng.")
        if duration:
            print(f"{wrong} clip sai / {duration/3600:.3f} giờ trên {reviewed} video đã duyệt đủ"
                  f" = {wrong*3600/duration:.2f} báo giả/giờ.")
        else:
            print("Chưa có video đã duyệt đủ.")
        for video, t, delay in delays:
            print(f"{video} tại {t:.3f}s, độ trễ báo gần nhất {delay:+.3f}s")
        if videos:
            metrics[cam] = dict(videos=videos, positives=positives, missed=missed,
                                reviewed=reviewed, reviewed_s=round(duration, 3),
                                incidents=total, covered=covered, coverage=covered/total if total else None,
                                false_clips=wrong, false_per_hour=wrong*3600/duration if duration else None,
                                delays=[dict(video=v, time_s=t, delay_s=round(d, 3)) for v, t, d in delays])
    return metrics

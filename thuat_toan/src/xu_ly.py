import csv
import sys

import cv2

from . import bao_cao as report
from .lay_mau import accident_class, scan
from .su_kien import find_events, plan_clips


def run(jobs, out, cfg, analyze, roi=None):
    out.mkdir(exist_ok=True, parents=True)
    rows, records = [], []
    with (out / cfg["summary"]).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(report.SUMMARY)
        for path, cam in jobs:
            duration = None
            try:
                data = analyze(path, cam)
                duration = data["duration"]
                timeline = []
                events = find_events(data, cam, cfg, roi, timeline)
                clips = plan_clips(events, duration, data["fps"], cfg)
                row = report.export(path, out, clips, events, cfg, cam, timeline)
            except Exception as exc:
                row = [path.name, report.ERROR, "", "", 0]
                print(f"{path.name} gặp lỗi {exc}", file=sys.stderr)
            writer.writerow(row)
            stream.flush()
            rows.append(row)
            records.append((path.name, cam, duration))
            print(f"{path.name} ({cam}) {row[1]} — {row[-1]} cặp video", flush=True)
    report.update_labels(out, records, cfg)
    return rows


def process(jobs, args, cfg, roi):
    from ultralytics import YOLO

    cv2.setNumThreads(cfg["threads"])
    model = YOLO(str(args.model))
    acc_id = accident_class(model)
    return run(jobs, args.out, cfg, lambda path, cam: scan(path, model, acc_id, cfg, cam), roi)

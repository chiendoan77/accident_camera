import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config.yaml"

if __name__ == "__main__":
    caller_dir = Path.cwd()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    python = re.search(r"(?m)^ +python: +([^#\r\n]+)", CONFIG.read_text(encoding="utf-8"))
    if python:
        exe = (ROOT / Path(python[1].strip().strip("\"'"))).resolve()
        if exe.is_file() and exe != Path(sys.executable).resolve():
            sys.exit(subprocess.call([str(exe), "-u", __file__, *sys.argv[1:]]))
    os.chdir(ROOT)

import cv2
import yaml

from thuat_toan.src import cctv, cut, dashcam, dau_vao, drive, frame, nhat_ky, report, traffic, upscale, winloss


@dataclass
class Result:
    source: Path
    folder: Path
    path: Path = None
    fps: float = 0
    scenes: frame.Scenes = None
    windows: list = field(default_factory=list)
    best: winloss.Window = None
    cache: dict = field(default_factory=dict)
    signal: object = None
    boxes: dict = field(default_factory=dict)
    passes: list = field(default_factory=list)
    camera: str = "chưa xét"
    confidence: float = 0.
    scores: tuple = ()
    flow: dict = field(default_factory=dict)
    tracks: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    error: str = ""


def detect(r, cfg, channels):
    print(r.source.name, "Tách cảnh", "".join(channels), flush=True)
    floor = winloss.motion_scales(r.scenes, r.signal, cfg["winloss"]) if r.scenes else None
    r.scenes = frame.analyze(r.path, r.fps, cfg["frame"], channels)
    if r.signal is None:
        r.signal = winloss.motion_signal(r.path, cfg["winloss"])
    r.windows, r.best = winloss.evaluate(r.path, r.fps, r.scenes, cfg["winloss"], r.cache, r.signal, floor)
    raw = max((w.score for w in r.windows), default=0.)
    traffic.refine(r, cfg)
    peak = r.best or max(r.windows, key=lambda w: w.score, default=None)
    top = peak.score if peak else 0.
    rejected = sum(w.reason == traffic.NO_VEHICLE for w in r.windows)
    positive = sum(w.vote > 0 for w in r.windows)
    if r.best:
        reason = r.best.reason
    elif not peak:
        reason = "Không có đoạn hợp lệ đủ dài"
    elif rejected:
        reason = "Loại cửa sổ thiếu phương tiện, các cửa sổ còn lại dưới ngưỡng"
    elif not positive:
        reason = "Không có phiếu dương và không đủ bằng chứng giao thông"
    else:
        reason = "Điểm cao nhất dưới ngưỡng WIN"
    r.passes.append(dict(channels="".join(channels), windows=len(r.windows),
                         positive_windows=positive, rejected_no_vehicle=rejected,
                         peak_before_traffic=round(raw, 6), peak_after_traffic=round(top, 6),
                         reason=reason))
    print(r.source.name, "WIN/LOSS", f"{top:.3f}", f"WIN t={r.best.start/r.fps:.2f}" if r.best else "LOSS", flush=True)


def lookback(r, first, cfg):
    camera = cfg["camera"]
    start, end = r.best.start, r.best.end
    a = next(a for a, b in r.scenes.valid if a <= start < b)
    samples = dashcam.read_buffer(r.path, max(a, start - round(r.fps * camera["context_s"])),
                                  end, cfg["frame"]["size"], max(1, round(r.fps * camera["step_s"])))
    r.camera, r.confidence, dash_score, cctv_score = dashcam.classify(samples, cfg)
    r.scores = dash_score, cctv_score
    if camera["force_type"] != "auto":
        r.notes.append("Đã ép loại camera theo cấu hình.")
    print(r.source.name, "Phân loại camera", r.camera, f"dash_cam={dash_score:.3f} cctv={cctv_score:.3f}", flush=True)
    if r.camera == "unknown":
        r.notes.append("unknown – không đủ bằng chứng phân loại, bỏ qua theo dõi.")
        return
    if a > first:
        r.notes.append("Có đổi cảnh trong khoảng xét ngược, ngắt theo dõi tại ranh giới cảnh.")
    size = cfg["frame"]["size"] if r.camera == "dash_cam" else None
    frames = dashcam.read_buffer(r.path, max(a, first), start + 1, size)
    if r.camera == "dash_cam":
        r.flow = dashcam.analyze(frames, cfg)
        if not r.flow:
            r.notes.append("Không đủ điểm để ước lượng chuyển động.")
    else:
        r.tracks = cctv.analyze(frames, r.fps, cfg["tracker"])
        if not r.tracks:
            r.notes.append("Không theo dõi được xe trong khoảng xét ngược.")


def export(r, cfg):
    files = cfg["files"]
    chosen = r.best or max(r.windows, key=lambda w: w.score, default=None)
    if chosen:
        cut.cut(r, chosen.start, chosen.end, r.folder / files["event"], cfg["upscale"])
    else:
        r.notes.append("Không có đoạn hợp lệ đủ dài để xuất cửa sổ.")
    if r.best:
        if r.best.vote <= cfg["winloss"]["weak_vote_max"]:
            r.notes.append("Ít phiếu tai nạn, cần xem lại hình ảnh để xác nhận.")
        first, last = cut.bounds(r, cfg)
        try:
            lookback(r, first, cfg)
        except Exception as exc:
            r.error = f"Phân tích trước sự kiện: {exc}"
            r.notes.append(r.error)
        cut.cut(r, first, last, r.folder / files["clip"], cfg["upscale"])
    report.write(r, cfg)


def fail(r, exc, cfg):
    r.error = str(exc) or type(exc).__name__
    print(r.source.name, "Lỗi", r.error, flush=True)
    try:
        r.folder.mkdir(parents=True, exist_ok=True)
        (r.folder / cfg["files"]["summary"]).write_text(f"Video: {r.source.name}\nLỗi: {r.error}\n", encoding="utf-8")
    except OSError as err:
        print(err)


def main(argv=(), cwd=None):
    parser, args = dau_vao.arguments(argv)
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    if args.drive_login:
        try:
            drive.connect(cfg["drive"], login=True)
        except Exception as exc:
            print("Đăng nhập Drive thất bại.", drive.describe(exc))
            return 1
        print("Đã xác nhận quyền ghi vào", cfg["drive"]["folder_name"])
        return 0
    paths, files, frame_cfg = cfg["paths"], cfg["files"], cfg["frame"]
    if cfg["camera"]["force_type"] not in ("auto", "dash_cam", "cctv"):
        raise ValueError("Sai camera.force_type")
    if len(set(files.values())) != len(files) or any(Path(v).name != v or not v for v in files.values()):
        raise ValueError("Tên file đầu ra phải riêng biệt và không chứa đường dẫn")
    if Path(paths["temporary"]).name != paths["temporary"]:
        raise ValueError("paths.temporary phải là tên file")
    cv2.setNumThreads(frame_cfg["threads"])
    folder, output = Path(paths["input"]), Path(paths["output"])
    output.mkdir(exist_ok=True, parents=True)
    if args.upload_only:
        uploader = drive.Uploader(cfg)
        for folder in dau_vao.select_outputs(args.videos, output, parser):
            uploader.upload(folder)
        return uploader.finish()
    uploader = drive.Uploader(cfg) if cfg["drive"]["enabled"] and not args.no_upload else None
    sources = dau_vao.select_videos(args.videos, paths, cwd or Path.cwd(), parser)
    if not sources:
        print("Không có video trong", folder)
        return
    counts = Counter(p.stem.lower() for p in sources)
    results = []
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        for index, p in enumerate(sources):
            r = Result(p, output / (p.stem if counts[p.stem.lower()] == 1 else p.name))
            results.append(r)
            try:
                r.folder.mkdir(exist_ok=True)
                for name in files.values():
                    (r.folder / name).unlink(missing_ok=True)
                work = Path(tmp) / str(index)
                work.mkdir()
                print(p.name, "Chuẩn hóa độ phân giải", flush=True)
                r.path, r.fps = upscale.upscale(p, work / paths["temporary"], cfg["upscale"])
                detect(r, cfg, frame_cfg["channels_first"])
            except Exception as exc:
                fail(r, exc, cfg)
        ratio = sum(r.best is not None for r in results) / len(results)
        print(f"Tỷ lệ WIN lượt đầu: {ratio:.1%}", flush=True)
        if ratio < frame_cfg["min_success_ratio"]:
            for r in results:
                if not r.error and not r.best:
                    previous = r.scenes, r.windows, r.best
                    try:
                        detect(r, cfg, frame_cfg["channels_fallback"])
                    except Exception as exc:
                        r.scenes, r.windows, r.best = previous
                        r.notes.append(f"Lỗi lượt bổ sung, giữ kết quả lượt đầu. {exc}")
        for r in results:
            if not r.error:
                try:
                    export(r, cfg)
                except Exception as exc:
                    fail(r, exc, cfg)
                else:
                    if uploader and r.best and not r.error:
                        uploader.upload(r.folder)
            print(r.source.name, r.error or "Đã xuất báo cáo", flush=True)
    try:
        nhat_ky.record(cfg, results, ratio)
    except OSError as exc:
        print(f"Không ghi được nhật ký cấu hình: {exc}")
    print(f"Hoàn tất {sum(not r.error for r in results)}/{len(results)} video.")
    if uploader:
        return uploader.finish()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], caller_dir))

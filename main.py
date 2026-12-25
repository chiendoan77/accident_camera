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

from thuat_toan.src import dau_vao, nhat_ky, b1_upscale, b2_winloss, b3_frame, b4_cctv, b4_dashcam, b5_cut, report


@dataclass
class Result:
    source: Path
    folder: Path
    path: Path = None
    fps: float = 0
    scenes: b3_frame.Scenes = None
    windows: list = field(default_factory=list)
    best: b2_winloss.Window = None
    cache: dict = field(default_factory=dict)
    signal: object = None
    camera: str = "chưa xét"
    confidence: float = 0.
    scores: tuple = ()
    flow: dict = field(default_factory=dict)
    tracks: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    error: str = ""


def detect(r, cfg, channels):
    print(r.source.name, "B3", "".join(channels), flush=True)
    r.scenes = b3_frame.analyze(r.path, r.fps, cfg["frame"], channels)
    if r.signal is None:
        r.signal = b2_winloss.motion_signal(r.path, cfg["winloss"])
    r.windows, r.best = b2_winloss.evaluate(r.path, r.fps, r.scenes, cfg["winloss"], r.cache, r.signal)
    top = max((w.score for w in r.windows), default=0.)
    print(r.source.name, "B2", f"{top:.3f}", f"WIN t={r.best.start/r.fps:.2f}" if r.best else "LOSS", flush=True)


def lookback(r, first, cfg):
    camera = cfg["camera"]
    start, end = r.best.start, r.best.end
    a = next(a for a, b in r.scenes.valid if a <= start < b)
    samples = b4_dashcam.read_buffer(r.path, max(a, start - round(r.fps * camera["context_s"])),
                                     end, cfg["frame"]["size"], max(1, round(r.fps * camera["step_s"])))
    r.camera, r.confidence, dash, cctv = b4_dashcam.classify(samples, cfg)
    r.scores = dash, cctv
    if camera["force_type"] != "auto":
        r.notes.append("Đã ép loại camera theo cấu hình.")
    print(r.source.name, "B4", r.camera, f"dash_cam={dash:.3f} cctv={cctv:.3f}", flush=True)
    if r.camera == "unknown":
        r.notes.append("unknown – không đủ bằng chứng phân loại, bỏ qua theo dõi.")
        return
    if a > first:
        r.notes.append("Có đổi cảnh trong khoảng xét ngược, ngắt theo dõi tại ranh giới cảnh.")
    size = cfg["frame"]["size"] if r.camera == "dash_cam" else None
    frames = b4_dashcam.read_buffer(r.path, max(a, first), start + 1, size)
    if r.camera == "dash_cam":
        r.flow = b4_dashcam.analyze(frames, cfg)
        if not r.flow:
            r.notes.append("Không đủ điểm để ước lượng chuyển động.")
    else:
        r.tracks = b4_cctv.analyze(frames, r.fps, cfg["tracker"])
        if not r.tracks:
            r.notes.append("Không theo dõi được xe trong khoảng xét ngược.")


def export(r, cfg):
    files = cfg["files"]
    chosen = r.best or max(r.windows, key=lambda w: w.score, default=None)
    if chosen:
        b5_cut.cut(r, chosen.start, chosen.end, r.folder / files["event"], cfg["upscale"])
    else:
        r.notes.append("Không có đoạn hợp lệ đủ dài để xuất cửa sổ.")
    if r.best:
        if r.best.vote <= cfg["winloss"]["weak_vote_max"]:
            r.notes.append("Ít phiếu tai nạn, cần xem lại hình ảnh để xác nhận.")
        first, last = b5_cut.bounds(r, cfg)
        try:
            lookback(r, first, cfg)
        except Exception as exc:
            r.error = f"B4: {exc}"
            r.notes.append(r.error)
        b5_cut.cut(r, first, last, r.folder / files["clip"], cfg["upscale"])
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
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    paths, files, frame = cfg["paths"], cfg["files"], cfg["frame"]
    if cfg["camera"]["force_type"] not in ("auto", "dash_cam", "cctv"):
        raise ValueError("Sai camera.force_type")
    if len(set(files.values())) != len(files) or any(Path(v).name != v or not v for v in files.values()):
        raise ValueError("Tên file đầu ra phải riêng biệt và không chứa đường dẫn")
    if Path(paths["temporary"]).name != paths["temporary"]:
        raise ValueError("paths.temporary phải là tên file")
    cv2.setNumThreads(frame["threads"])
    folder, output = Path(paths["input"]), Path(paths["output"])
    output.mkdir(exist_ok=True, parents=True)
    sources = dau_vao.select_videos(argv, paths, cwd or Path.cwd())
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
                print(p.name, "B1", flush=True)
                r.path, r.fps = b1_upscale.upscale(p, work / paths["temporary"], cfg["upscale"])
                detect(r, cfg, frame["channels_first"])
            except Exception as exc:
                fail(r, exc, cfg)
        ratio = sum(r.best is not None for r in results) / len(results)
        print(f"Tỷ lệ WIN lượt đầu: {ratio:.1%}", flush=True)
        if ratio < frame["min_success_ratio"]:
            for r in results:
                if not r.error:
                    try:
                        detect(r, cfg, frame["channels_fallback"])
                    except Exception as exc:
                        fail(r, exc, cfg)
        for r in results:
            if not r.error:
                try:
                    export(r, cfg)
                except Exception as exc:
                    fail(r, exc, cfg)
            print(r.source.name, r.error or "Đã xuất báo cáo", flush=True)
    try:
        nhat_ky.record(cfg, results, ratio)
    except OSError as exc:
        print(f"Không ghi được nhật ký cấu hình: {exc}")
    print(f"Hoàn tất {sum(not r.error for r in results)}/{len(results)} video.")


if __name__ == "__main__":
    main(sys.argv[1:], caller_dir)
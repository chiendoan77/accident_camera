import argparse
from pathlib import Path

from .bao_cao import video_folder
from .su_kien import load_roi

ROOT = Path(__file__).resolve().parents[2]


def confidence(value):
    text = str(value).strip().replace(",", ".")
    try:
        number = float(text[:-1]) / 100 if text.endswith("%") else float(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Ngưỡng phải là số từ 0 đến 1 hoặc tỷ lệ phần trăm.") from exc
    if not 0 <= number <= 1:
        raise argparse.ArgumentTypeError("Ngưỡng phải nằm trong khoảng 0 đến 1 hoặc 0% đến 100%.")
    return number


def arguments(argv, cfg):
    parser = argparse.ArgumentParser(description="Phát hiện tai nạn và cắt clip để duyệt.")
    parser.add_argument("videos", nargs="*", metavar="VIDEO", help="Tên video, đường dẫn hoặc thư mục.")
    parser.add_argument("--cam", choices=cfg["cameras"], help="Chọn loại camera")
    parser.add_argument("--roi", type=Path, help="Đa giác JSON theo pixel gốc, chỉ dùng cho CCTV")
    parser.add_argument("--model", type=Path, default=ROOT / cfg["model"])
    parser.add_argument("--conf", type=confidence, default=str(cfg["confidence"]),
                        help="Ngưỡng Accident dùng cho lượt này, ví dụ 0.50 hoặc 50%%")
    parser.add_argument("--out", type=Path, default=ROOT / cfg["output"])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--evaluate", action="store_true", help="Đánh giá trên dữ liệu đã duyệt.")
    mode.add_argument("--drive-login", action="store_true", help="Đăng nhập Google Drive.")
    mode.add_argument("--upload-only", action="store_true", help="Gửi clip đã duyệt đúng theo tên thư mục.")
    mode.add_argument("--no-upload", action="store_true", help="Chỉ xử lý trên máy (mặc định).")
    args = parser.parse_intermixed_args(argv)
    if (args.drive_login or args.evaluate) and args.videos:
        parser.error("Chế độ này không nhận tên video.")
    return parser, args


def select_outputs(names, output, parser):
    folders = {p.name.casefold(): p for p in output.iterdir() if p.is_dir() and not p.is_symlink()}
    if not names:
        return sorted(folders.values())
    missing = [n for n in names if n.casefold() not in folders]
    if missing:
        parser.error(f"Không tìm thấy thư mục kết quả {missing!r}")
    return list(dict.fromkeys(folders[n.casefold()] for n in names))


def sources(source, cam, config):
    cfg = config["detect"]
    root = ROOT / config["paths"]["input"]
    if source is None:
        folders = [(root / kind, kind) for kind in cfg["cameras"] if not cam or kind == cam]
    else:
        path = source.expanduser()
        if not path.exists() and path.name == str(path):
            matches = [root / kind / path for kind in cfg["cameras"]
                       if (not cam or kind == cam) and (root / kind / path).is_file()]
            if len(matches) > 1:
                raise ValueError(f"Trùng tên video {path}. Hãy chọn --cam hoặc nhập đường dẫn đầy đủ.")
            if len(matches) == 1:
                path = matches[0]
        if not path.exists():
            raise ValueError(f"Không tìm thấy nguồn {path}")
        if not path.is_dir():
            if path.suffix.lower() not in cfg["extensions"]:
                raise ValueError(f"Định dạng video chưa hỗ trợ {path.name}")
            kind = path.parent.name.lower()
            return [(path, cam or (kind if kind in cfg["cameras"] else cfg["default_camera"]))]
        kind = path.name.lower()
        folders = [(path, cam or (kind if kind in cfg["cameras"] else cfg["default_camera"]))]
        if path.resolve() == root.resolve():
            return sources(None, cam, config)
    return [(path, kind) for folder, kind in folders if folder.is_dir()
            for path in sorted(folder.iterdir()) if path.is_file() and path.suffix.lower() in cfg["extensions"]]


def select_jobs(args, config, parser):
    cfg = config["detect"]
    if cfg["fps_divisor"] <= 0 or cfg["window_s"] <= 0 or cfg["fallback_fps"] <= 0:
        parser.error("fps_divisor, window_s và fallback_fps phải dương.")
    if type(cfg["min_consecutive"]) is not int or cfg["min_consecutive"] < 1:
        parser.error("min_consecutive phải là số nguyên dương.")
    if cfg["pre_s"] < 0 or cfg["post_s"] < 0:
        parser.error("Thời lượng trước và sau cửa sổ phải từ 0 giây trở lên.")
    try:
        paths = [Path.from_uri(v) if v.lower().startswith("file:") else Path(v) for v in args.videos]
        jobs = [(p.resolve(), cam) for source in paths or [None]
                for p, cam in sources(source, args.cam, config)]
        jobs = list(dict.fromkeys(jobs))
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))
    if not jobs:
        parser.error("Không tìm thấy video nào.")
    names = [video_folder(p.name, cfg).casefold() for p, _ in jobs]
    if len(set(names)) != len(jobs):
        parser.error("Trùng tên kết quả. Hãy chạy từng thư mục với --out riêng.")
    if args.roi and any(cam != "cctv" for _, cam in jobs):
        parser.error("--roi chỉ áp dụng khi tất cả đầu vào là CCTV.")
    if not args.model.is_file():
        parser.error(f"Không tìm thấy mô hình {args.model}")
    try:
        roi = load_roi(args.roi) if args.roi else None
    except (OSError, ValueError, TypeError) as exc:
        parser.error(f"ROI không hợp lệ. {exc}")
    return jobs, roi

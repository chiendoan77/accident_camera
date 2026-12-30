import argparse
from pathlib import Path


def arguments(argv):
    parser = argparse.ArgumentParser(description="Phân tích video giao thông trên máy.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--drive-login", action="store_true", help="Đăng nhập và kiểm tra thư mục Google Drive.")
    mode.add_argument("--no-upload", action="store_true", help="Chỉ xử lý trên máy.")
    mode.add_argument("--upload-only", action="store_true", help="Tải các thư mục kết quả đã có, có thể chỉ định tên thư mục.")
    parser.add_argument("videos", nargs="*", metavar="VIDEO",
                        help="Đường dẫn video hoặc tên tệp trong thư mục đầu vào. Bỏ trống để xử lý cả thư mục.")
    args = parser.parse_intermixed_args(argv)
    if args.drive_login and args.videos:
        parser.error("--drive-login không nhận tên video.")
    return parser, args


def select_outputs(names, output, parser):
    folders = {p.name.casefold(): p for p in output.iterdir() if p.is_dir() and not p.is_symlink()}
    if not names:
        return sorted(folders.values())
    missing = [n for n in names if n.casefold() not in folders]
    if missing:
        parser.error(f"Không tìm thấy thư mục kết quả {missing!r}")
    return list(dict.fromkeys(folders[n.casefold()] for n in names))


def select_videos(videos, paths, cwd, parser):
    folder = Path(paths["input"])
    extensions = {ext.lower() for ext in paths["extensions"]}
    if not videos:
        folder.mkdir(exist_ok=True, parents=True)
        return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in extensions)

    selected = {}
    for value in videos:
        try:
            if value.lower().startswith("file:"):
                source = Path.from_uri(value)
            else:
                path = Path(value).expanduser()
                source = cwd / path
                if value == path.name and not source.is_file():
                    source = folder / path
            source = source.resolve()
        except (ValueError, OSError, RuntimeError) as exc:
            parser.error(f"Đường dẫn không hợp lệ {value!r} ({exc})")
        if not source.is_file():
            parser.error(f"Không tìm thấy tệp video {value!r}")
        if source.suffix.lower() not in extensions:
            parser.error(f"Định dạng video chưa hỗ trợ {source.name!r}")
        key = source.name.casefold()
        if key in selected and selected[key] != source:
            parser.error(f"Hai video trùng tên {source.name!r}. Hãy đổi tên một tệp để tránh ghi đè.")
        selected[key] = source
    return list(selected.values())

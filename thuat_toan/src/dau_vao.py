import argparse
from pathlib import Path


def select_videos(argv, paths, cwd):
    parser = argparse.ArgumentParser(description="Phân tích video giao thông trên máy.")
    parser.add_argument("videos", nargs="*", metavar="VIDEO",
                        help="Đường dẫn video hoặc tên tệp trong thư mục đầu vào. Bỏ trống để xử lý cả thư mục.")
    args = parser.parse_args(argv)
    folder = Path(paths["input"])
    extensions = {ext.lower() for ext in paths["extensions"]}
    if not args.videos:
        folder.mkdir(exist_ok=True, parents=True)
        return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in extensions)

    selected = {}
    for value in args.videos:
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
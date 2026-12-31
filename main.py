import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config.yaml"

if __name__ == "__main__":
    python = re.search(r"(?m)^ +python: +([^#\r\n]+)", CONFIG.read_text(encoding="utf-8"))
    if python:
        exe = (ROOT / python[1].strip().strip("\"'")).resolve()
        if exe.is_file() and exe != Path(sys.executable).resolve():
            sys.exit(subprocess.call([str(exe), "-u", __file__, *sys.argv[1:]]))
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import yaml

from thuat_toan.src import bao_cao, dau_vao, drive, xu_ly


def main(argv=None):
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    cfg = config["detect"]
    parser, args = dau_vao.arguments(argv, cfg)
    if args.evaluate:
        try:
            bao_cao.evaluate(args.out, cfg, args.cam)
        except (OSError, KeyError, ValueError) as exc:
            parser.error(f"Không đọc được dữ liệu đánh giá. {exc}")
        return 0
    if args.drive_login:
        return drive.login(config["drive"])
    if args.upload_only:
        if not args.out.is_dir():
            parser.error(f"Không tìm thấy thư mục kết quả {args.out}")
        folders = dau_vao.select_outputs(args.videos, args.out, parser)
        uploader = drive.Uploader(config)
        for folder in folders:
            uploader.upload(folder)
        return uploader.finish()

    jobs, roi = dau_vao.select_jobs(args, config, parser)
    cfg["confidence"] = args.conf
    rows = xu_ly.process(jobs, args, cfg, roi)
    print(f"Đã ghi {len(rows)} video vào {args.out / cfg['summary']}")
    return int(any(row[1] == bao_cao.ERROR for row in rows))


if __name__ == "__main__":
    sys.exit(main())

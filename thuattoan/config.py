"""Đọc config.yaml ở thư mục gốc dự án; mỗi module lấy giá trị của mục mình."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILE = ROOT / "config.yaml"
CONFIG = (yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8-sig")) or {}) if CONFIG_FILE.exists() else {}


def apply(section, namespace):
    """Ghi đè hằng số trong module bằng giá trị ở mục `section` (khoá thường -> HẰNG SỐ)."""
    for key, value in (CONFIG.get(section) or {}).items():
        name = key.upper()
        if name not in namespace:
            raise KeyError(f"config.yaml: không có tham số '{section}.{key}'")
        namespace[name] = tuple(value) if isinstance(namespace[name], tuple) else value

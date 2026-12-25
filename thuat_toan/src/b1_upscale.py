import math
import subprocess
from contextlib import contextmanager
from fractions import Fraction

import cv2
import imageio_ffmpeg


@contextmanager
def capture(path):
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise ValueError(f"Không mở được {path.name}")
        yield cap
    finally:
        cap.release()


def ffmpeg(*args):
    proc = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-y", "-v", "error",
                           *map(str, args)], stderr=subprocess.PIPE)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode(errors="replace").strip())


def upscale(source, target, cfg):
    with capture(source) as cap:
        fps = cap.get(cv2.CAP_PROP_FPS)
        height = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
        if not math.isfinite(fps) or fps <= 0 or not cap.grab():
            raise ValueError("Video rỗng hoặc FPS không hợp lệ")
    if height >= cfg["height"]:
        return source, fps
    k = cfg["kernel"]
    filters = (f"scale=-2:{cfg['height']}:flags=lanczos,"
               f"unsharp={k}:{k}:{cfg['sharpen_amount']}")
    ffmpeg("-i", source, "-vf", filters, "-r", Fraction(fps).limit_denominator(100000),
           "-an", "-c:v", "libx264", "-crf", cfg["crf"], "-preset", cfg["preset"],
           "-pix_fmt", "yuv420p", target)
    return target, fps
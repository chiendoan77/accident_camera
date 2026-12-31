import subprocess
from contextlib import contextmanager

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

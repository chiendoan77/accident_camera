from .b1_upscale import ffmpeg


def bounds(result, cfg):
    fps, event = result.fps, result.best
    start = event.start - round(fps * cfg["lookback_s"])
    end = event.end + round(fps * cfg["after_s"])
    first = max(0, start)
    last = min(len(result.scenes.ids), end)
    for a, b in result.scenes.excluded:
        if b <= event.start:
            first = max(first, b)
        if a >= event.end:
            last = min(last, a)
    if first > start:
        result.notes.append(f"Thiếu {(first-start)/fps:.2f}s trước sự kiện do đầu video hoặc đoạn bị loại.")
    if last < end:
        result.notes.append(f"Thiếu {(end-last)/fps:.2f}s sau sự kiện do cuối video hoặc đoạn bị loại.")
    return first, last


def cut(result, first, last, output, cfg):
    offset = first / result.fps
    duration = (last - first) / result.fps
    args = ["-ss", offset, "-i", result.path]
    if result.source != result.path:
        args.extend(["-ss", offset, "-i", result.source])
    audio = "1:a:0?" if result.source != result.path else "0:a:0?"
    ffmpeg(*args, "-map", "0:v:0", "-map", audio, "-t", duration,
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", cfg["clip_preset"],
           "-crf", cfg["clip_crf"], "-c:a", "aac", "-movflags", "+faststart", output)
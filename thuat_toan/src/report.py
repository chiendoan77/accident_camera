import csv
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def write_csv(r, path):
    windows = {w.start: w for w in r.windows}
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow("frame,time_s,scene_id,scene_diff,winloss_score,winloss_label,camera_type,flow_mag,track_id,x,y,speed".split(","))
        for i, (scene, diff) in enumerate(zip(r.scenes.ids, r.scenes.diff)):
            w = windows.get(i)
            mag, x, y = r.flow.get(i, ("", "", ""))
            for ident, px, py, speed in r.tracks.get(i, [("", x, y, "")]):
                writer.writerow([i, round(i/r.fps, 6), scene, round(diff, 6), w.score if w else "",
                                 w.label if w else "", r.camera, mag, ident, px, py, speed])


def chart(title, ylabel, draw, path, dpi):
    fig, ax = plt.subplots(figsize=(10, 3.6), layout="constrained")
    try:
        ax.set_title(title, loc="left", fontsize=14, fontweight="bold", pad=14, color="#143452")
        ax.set(xlabel="Thời gian trong video (giây)", ylabel=ylabel)
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", alpha=.22)
        draw(ax)
        handles, labels = ax.get_legend_handles_labels()
        if handles:
            ax.legend(loc="upper left", bbox_to_anchor=(1, 1), frameon=False, fontsize=9)
        fig.savefig(path, dpi=dpi)
    finally:
        plt.close(fig)


def graphs(r, cfg):
    files = cfg["files"]
    dpi = cfg["report"]["dpi"]
    fps = r.fps

    def scores(ax):
        for j, (a, b) in enumerate(r.scenes.excluded):
            ax.axvspan(a/fps, b/fps, color="#b6b6b6", alpha=.45, label="Đã loại" if not j else None)
        for label, color in [("LOSS", "#3778a5"), ("WIN", "#008462")]:
            selected = [w for w in r.windows if w.label == label]
            if selected:
                ax.scatter([w.start/fps for w in selected], [w.score for w in selected],
                           color=color, s=10, label=label)
        threshold = cfg["winloss"]["threshold"]
        ax.axhline(threshold, color="#9c4c26", linestyle="--", linewidth=1, label=f"Ngưỡng {threshold:g}")
        if r.best:
            t = r.best.start/fps
            ax.axvspan(t, r.best.end/fps, color="#ffbb49", alpha=.35)
            ax.scatter([t], [r.best.score], s=95, color="#d05218", marker="*", zorder=4, label=f"t = {t:.2f}s")
        ax.set(xlim=(0, len(r.scenes.ids)/fps), ylim=(-.04, 1.06))

    def flow(ax):
        points = sorted(r.flow.items())
        if points:
            times = [i/fps for i, _ in points]
            values = [v[0] for _, v in points]
            ax.plot(times, values, color="#17668e", linewidth=1.6, label="Sau bù camera")
            peaks = [(i/fps, mag) for i, (mag, x, _) in points if x != ""]
            if peaks:
                ax.scatter(*zip(*peaks), c="#c65522", s=16, label="Cụm bất thường", zorder=3)
        else:
            ax.text(.5, .5, "Không đủ điểm theo dõi", ha="center", transform=ax.transAxes)

    def tracks(ax):
        series = defaultdict(list)
        for i, vehicles in sorted(r.tracks.items()):
            for ident, x, y, speed in vehicles:
                series[ident].append((i/fps, speed if speed != "" else np.nan))
        for ident in sorted(series, key=lambda k: -len(series[k]))[:cfg["report"]["max_tracks"]]:
            ax.plot(*zip(*series[ident]), linewidth=1.5, marker=".", markersize=3, label=f"ID {ident}")
        if not series:
            ax.text(.5, .5, "Không có xe được theo dõi", ha="center", transform=ax.transAxes)

    name = r.source.name
    chart(f"{name}  •  WIN/LOSS theo thời điểm bắt đầu cửa sổ", "Điểm", scores,
          r.folder / files["scores"], dpi)
    if r.camera == "dash_cam":
        chart(f"{name}  •  Optical Flow trước sự kiện", "Độ dịch chuyển (px/frame)",
              flow, r.folder / files["flow"], dpi)
    if r.camera == "cctv":
        chart(f"{name}  •  ByteTrack trước sự kiện", "Tốc độ ảnh (px/s)",
              tracks, r.folder / files["tracks"], dpi)


def write(r, cfg):
    files = cfg["files"]
    write_csv(r, r.folder / files["csv"])
    graphs(r, cfg)
    excluded = ", ".join(f"[{a/r.fps:.2f}, {b/r.fps:.2f})s" for a, b in r.scenes.excluded)
    count = sum(w.label == "WIN" for w in r.windows)
    lines = [f"Video: {r.source.name}", f"Camera: {r.camera}",
             f"Độ tin cậy (điểm quy tắc): {r.confidence:.1%}" if r.scores else "Độ tin cậy: chưa xét",
             "Dùng kênh V: " + ("có" if "V" in r.scenes.channels else "không"),
             f"Đoạn loại do khuôn mặt xuất hiện lâu: {excluded or 'không có'}",
             f"Số cửa sổ WIN: {count} | LOSS: {len(r.windows)-count}"]
    if r.passes:
        lines.append(f"Căn cứ: {r.passes[-1]['reason']}. Ngưỡng WIN {cfg['winloss']['threshold']}.")
    if r.scores:
        lines.append("Điểm dash_cam: {:.3f} | cctv: {:.3f}".format(*r.scores))
    if r.best:
        lines += [f"t = {r.best.start/r.fps:.3f}s | kết thúc: {r.best.end/r.fps:.3f}s",
                  f"WIN – điểm {r.best.score:.4f}, tỷ lệ phiếu {r.best.vote:.1%}.",
                  "Sự kiện nghi vấn, cần đối chiếu hình ảnh để kết luận tai nạn."]
    else:
        lines += ["t: không có", "LOSS – không phát hiện."]
        if r.windows:
            w = max(r.windows, key=lambda w: w.score)
            lines.append(f"Đoạn đối chiếu LOSS có điểm cao nhất {w.score:.4f} từ {w.start/r.fps:.3f}s.")
    if r.camera == "dash_cam":
        lines.append(f"Optical Flow: {sum(x != '' for _, x, _ in r.flow.values())} frame có cụm chuyển động bất thường.")
    if r.camera == "cctv":
        lines.append(f"ByteTrack: {len({row[0] for rows in r.tracks.values() for row in rows})} ID xe, tốc độ theo px/s.")
    lines += [f"Cảnh báo: {note}" for note in r.notes]
    (r.folder / files["summary"]).write_text("\n".join(lines) + "\n", encoding="utf-8")

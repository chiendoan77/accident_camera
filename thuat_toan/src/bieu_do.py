import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator, PercentFormatter

BLUE = "#477BD6"
INK = "#253247"
MUTED = "#586577"
GRID = "#E0E4EA"


def plot_line(ax, times, values):
    ax.spines[:].set_visible(False)
    ax.yaxis.tick_right()
    ax.tick_params(colors=MUTED, length=0, pad=8, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=.8)
    ax.set_axisbelow(True)
    ax.plot(times, values, color=BLUE, linewidth=1.5, solid_joinstyle="round")
    valid = np.isfinite(values)
    isolated = valid & ~np.r_[False, valid[:-1]] & ~np.r_[valid[1:], False]
    ax.scatter(times[isolated], values[isolated], color=BLUE, s=10)


def draw(target, video, cam, samples, events, cfg):
    times = np.array([s["time"] for s in samples])
    scores = np.array([s["score"] for s in samples])
    peak = cfg["cameras"][cam]["peak"]
    fig = Figure(figsize=(14, 7.5), dpi=120, facecolor="white")
    upper, lower = fig.subplots(2, 1, sharex=True, height_ratios=(2, 1))
    fig.subplots_adjust(left=.042, right=.935, bottom=.06, top=.784, hspace=.37)
    fig.text(.042, .94, f"{cam.upper()}   /   {video}", color=INK, size=16, weight="bold")
    fig.text(.935, .94, f"{len(times):,} mẫu   ·   {len(events)} lần báo",
             color=MUTED, ha="right", size=11)

    upper.set_title("Accident   ·   Độ tin cậy theo thời gian (giây)", loc="left",
                    color=INK, size=11, weight="bold", pad=18)
    upper.xaxis.tick_top()
    upper.xaxis.set_major_locator(MaxNLocator(nbins=cfg["time_ticks"], min_n_ticks=2))
    upper.tick_params(axis="x", labeltop=True, labelrotation=90)
    upper.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    upper.set_ylim(-.025, 1.06)
    upper.set_yticks(np.linspace(0, 1, 6))
    if len(times) == 1:
        upper.set_xlim(times[0], times[0] + 1 / cfg["target_fps"])
        upper.set_xticks(times)
    else:
        upper.set_xlim(times[0], times[-1])
    plot_line(upper, times, scores)
    upper.axhline(peak, color="#8995A6", ls=(0, (4, 4)), lw=1, label=f"Ngưỡng đỉnh {peak:.0%}")
    for level, color, label in (("xac_nhan", "#098075", "Xác nhận"), ("nghi_ngo", "#CF7800", "Nghi ngờ")):
        alerts = [e["time"] for e in events if e["level"] == level]
        if alerts:
            upper.scatter(alerts, [1.025] * len(alerts), color=color, marker="v", s=40,
                          zorder=4, clip_on=False, label=label)
    upper.legend(loc="lower right", bbox_to_anchor=(1, 1.17), ncol=3,
                 frameon=False, labelcolor=MUTED, fontsize=10, borderaxespad=0)
    if not scores.any():
        upper.text(.5, .35, "Không có hộp Accident đạt ngưỡng trong vùng xét",
                   transform=upper.transAxes, ha="center", color=MUTED, size=11)

    if cam == "dash":
        title = "Optical Flow   ·   Chuyển động dư (% chiều rộng ảnh/giây)"
        values = np.array([s["flow"] for s in samples], dtype=float)
    else:
        title = "Tracking   ·   Số vùng Accident được theo dõi"
        values = np.array([len(s["ids"]) for s in samples])
    lower.set_title(title, loc="left", color=INK, size=11, weight="bold", pad=14)
    lower.tick_params(axis="x", labelbottom=False)
    lower.yaxis.set_major_locator(MaxNLocator(nbins=4, integer=cam == "cctv"))
    plot_line(lower, times, values)
    maximum = max(1., np.nanmax(values)) if np.isfinite(values).any() else 1.
    lower.set_ylim(-.04 * maximum, 1.06 * maximum)
    fig.savefig(target, format="png")

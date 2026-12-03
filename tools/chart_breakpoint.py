"""Draw docs/img/breakpoint.png from the round-2 breakpoint timeline (run from the repo root)."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm

for f in ["/usr/share/fonts/opentype/inter/Inter-Regular.otf", "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf"]:
    try:
        fm.fontManager.addfont(f)
    except (OSError, RuntimeError):
        pass  # font not installed: matplotlib falls back to its default
plt.rcParams.update({"font.family": "Inter", "font.size": 11})

TEXT, TEXT2, GRID, SERIES, SLO = "#191919", "#666666", "#e6e6e6", "#257de0", "#8a8a8a"
t = [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5, 5.5, 6, 6.5, 7, 7.5]
rps = [52.2, 112.8, 171.4, 229.7, 288.2, 346.7, 405.0, 463.3, 522.6, 580.6, 636.7, 696.0, 646.2, 508.5, 589.0, 439.5]
p95 = [198, 225, 204, 180, 197, 203, 212, 231, 225, 209, 217, 227, 1348, 2946, 3401, 3466]
inst = [4, 4, 5, 5, 6, 6, 8, 10, 11, 11, 11, 11, 21, 21, 21, 21]
x = [v + 0.25 for v in t]  # plot at bucket centre

fig, axes = plt.subplots(3, 1, figsize=(10, 7.2), sharex=True, gridspec_kw={"hspace": 0.35})
panels = [
    (axes[0], rps, "Throughput (requests per second)", "{:.0f}"),
    (axes[1], p95, "Latency p95 (ms)", "{:.0f}"),
    (axes[2], inst, "Function App instances serving traffic", "{:.0f}"),
]
for ax, y, title, _fmt in panels:
    ax.axvspan(6.0, 8.0, color="#f3f3f3", zorder=0)
    ax.plot(x, y, color=SERIES, lw=2, marker="o", ms=4.5, zorder=3)
    ax.set_title(title, loc="left", color=TEXT, fontsize=12, fontweight="semibold", pad=6)
    ax.grid(axis="y", color=GRID, lw=1)
    ax.set_axisbelow(True)
    for side in ["top", "right", "left"]:
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#cccccc")
    ax.tick_params(colors=TEXT2, length=0)
    ax.set_xlim(0, 8)
    ax.set_ylim(bottom=0, top=max(y) * 1.12)

# annotations
axes[0].annotate("peak 696 req/s", (5.75, 696), xytext=(4.1, 690), color=TEXT, fontsize=10,
                 arrowprops=dict(arrowstyle="-", color=TEXT2, lw=1))
axes[1].axhline(500, color=SLO, lw=1.2, ls=(0, (4, 3)), zorder=2)
axes[1].text(0.05, 560, "SLO 500 ms", color=TEXT2, fontsize=9.5)
axes[1].annotate("p95 stays ~200–230 ms\nup to ~700 req/s", (4.0, 230), xytext=(2.4, 1500), color=TEXT, fontsize=10,
                 arrowprops=dict(arrowstyle="-", color=TEXT2, lw=1))
axes[1].annotate("limit reached:\np95 3.4 s, errors 1.3 %", (7.25, 3401), xytext=(4.3, 2700), color=TEXT, fontsize=10,
                 arrowprops=dict(arrowstyle="-", color=TEXT2, lw=1))
axes[2].annotate("4 → 11 instances as load grows", (3.75, 10), xytext=(4.25, 3.2), color=TEXT, fontsize=10,
                 arrowprops=dict(arrowstyle="-", color=TEXT2, lw=1))
axes[2].annotate("platform adds instances (21), but Cosmos DB\nhit 100 % RU and throttled (HTTP 429)", (6.25, 21), xytext=(2.3, 14.5), color=TEXT, fontsize=10,
                 arrowprops=dict(arrowstyle="-", color=TEXT2, lw=1))
axes[2].set_xlabel("Minutes into test", color=TEXT2)
axes[0].text(7.0, 760, "saturated", color=TEXT2, fontsize=9.5, ha="center")

fig.suptitle("Breakpoint test – VidShare staging, Azure Functions Flex Consumption (1 Dec 2026)",
             x=0.075, ha="left", color=TEXT, fontsize=13.5, fontweight="semibold", y=0.98)
fig.text(0.075, 0.005, "k6 on a GitHub-hosted runner, arrival rate ramped to 400 iterations/s (feed + video + comments), 30-second buckets. "
         "Errors stayed below 0.02 % until the shaded phase.", color=TEXT2, fontsize=8.5)
fig.savefig("docs/img/breakpoint.png", dpi=200, bbox_inches="tight", facecolor="white")
print("saved")

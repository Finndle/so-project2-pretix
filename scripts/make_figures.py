#!/usr/bin/env python3
"""Generate report figures from the measured CSV summaries.

Run from the repository root:
  python scripts/make_figures.py

The numeric arrays below are frozen medians from the archived result files,
not recomputed from the newest run.  This keeps the submitted figures stable
when the report is rebuilt; the raw CSVs remain the source of truth.
"""

from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

matplotlib.use("Agg")

OUT = Path("report/figures")
OUT.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlesize": 11,
    "axes.labelsize": 10,
    "legend.fontsize": 9,
    "figure.dpi": 160,
    "savefig.dpi": 160,
    "axes.spines.top": False,
    "axes.spines.right": False,
})

BLUE = "#3B6EA8"
ORANGE = "#D07A2D"
GREEN = "#4C8C5A"
RED = "#B54A4A"
GRAY = "#666666"

# Formal baseline: median of 5 runs, 200 orders/run.
workers = [1, 2, 4, 8]
tp20 = [12.756, 22.681, 26.783, 26.318]
p9520 = [1598.076, 924.986, 804.670, 789.554]
tp50 = [12.300, 21.740, 26.737, 26.067]
p9550 = [4231.509, 2291.269, 1908.629, 1915.990]


def style_axes(ax):
    ax.grid(axis="y", color="#DDDDDD", linewidth=0.8)
    ax.set_axisbelow(True)


def save(fig, name):
    path = OUT / name
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    print(path)


# 0. Architecture
from matplotlib.patches import FancyBboxPatch

fig, ax = plt.subplots(figsize=(10, 2.8))
ax.set_xlim(0, 10)
ax.set_ylim(0, 3)
ax.axis("off")

boxes = [
    (0.2, 1.1, 1.7, 0.9, "Load generator\n(Python threads)", "#E8EEF7"),
    (2.2, 1.1, 1.6, 0.9, "Nginx\n+ Gunicorn\n(4 workers)", "#DCE8F5"),
    (4.1, 1.1, 1.8, 0.9, "Django / pretix\norder API", "#DCE8F5"),
    (6.3, 1.1, 1.8, 0.9, "PostgreSQL\nadvisory lock\n+ orders", "#F6E3D3"),
    (4.0, 0.1, 0.9, 0.55, "Redis", "#E5F0E4"),
    (5.0, 0.1, 0.9, 0.55, "Celery", "#E5F0E4"),
]
for x, y, w, h, label, color in boxes:
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.04",
                                linewidth=1, edgecolor="#555555", facecolor=color))
    ax.text(x + w / 2, y + h / 2, label, ha="center", va="center", fontsize=9)

for x1, x2 in [(1.9, 2.2), (3.8, 4.1), (5.9, 6.3)]:
    ax.annotate("", xy=(x2, 1.55), xytext=(x1, 1.55),
                arrowprops=dict(arrowstyle="->", color="#555555", lw=1.2))
for x2 in [4.45, 5.45]:
    ax.annotate("", xy=(x2, 0.65), xytext=(x2, 1.10),
                arrowprops=dict(arrowstyle="->", color=GREEN, lw=1.0, linestyle="--"))
ax.text(4.4, 0.78, "async", fontsize=7.5, color=GREEN)
ax.text(7.2, 0.65, "hot quota lock", ha="center", va="center", fontsize=8, color=RED)
ax.set_title("Request path and the hot-quota critical section", fontsize=11)
fig.tight_layout()
save(fig, "fig_architecture.png")


# 1. Worker scaling: throughput and p95
fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
for ax, values, title, ylabel in [
    (axes[0], (tp20, tp50), "Throughput vs Gunicorn workers", "orders/s"),
    (axes[1], (p9520, p9550), "p95 vs Gunicorn workers", "p95 (ms)"),
]:
    ax.plot(workers, values[0], marker="o", color=BLUE, label="concurrency 20")
    ax.plot(workers, values[1], marker="s", color=ORANGE, label="concurrency 50")
    ax.set_xscale("log", base=2)
    ax.set_xticks(workers)
    ax.set_xticklabels([str(w) for w in workers])
    ax.set_xlabel("Gunicorn workers")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.axvline(4, color=GRAY, linestyle=":", linewidth=1)
    style_axes(ax)
    ax.legend(frameon=False)
axes[0].annotate("4-worker knee", xy=(4, 26.8), xytext=(4.6, 20),
                 arrowprops=dict(arrowstyle="->", color=GRAY), color=GRAY)
axes[1].annotate("8 workers: one run\nhad 4x409", xy=(8, 789.6), xytext=(4.6, 2400),
                 arrowprops=dict(arrowstyle="->", color=RED), color=RED, fontsize=8)
fig.tight_layout()
save(fig, "fig_worker_scaling.png")

# 2. Lock wait: 4 vs 8 workers at 20 concurrency (profiling runs)
fig, axes = plt.subplots(1, 2, figsize=(8.5, 3.4))
labels = ["4 workers", "8 workers"]
lock_mean = [45.72, 190.94]
throughput = [24.5, 23.6]
p95 = [1583.9, 1986.7]
colors = [BLUE, RED]

axes[0].bar(labels, lock_mean, color=colors, width=0.55)
for i, v in enumerate(lock_mean):
    axes[0].text(i, v + 6, f"{v:.1f} ms", ha="center", fontsize=9)
axes[0].set_ylabel("advisory-lock mean (ms)")
axes[0].set_title("Mean lock wait per order")
style_axes(axes[0])

axes[1].bar(labels, throughput, color=colors, width=0.55)
for i, v in enumerate(throughput):
    axes[1].text(i, v + 0.6, f"{v:.1f}/s", ha="center", fontsize=9)
axes[1].set_ylabel("orders/s")
axes[1].set_title("Throughput at 20 concurrency")
axes[1].set_ylim(0, 30)
style_axes(axes[1])
fig.tight_layout()
save(fig, "fig_lock_4v8.png")

# 3. DB time breakdown at 4 workers / 50 concurrency
fig, ax = plt.subplots(figsize=(7.2, 1.7))
lock_ms = 46.30
other_ms = 52.95 - lock_ms
ax.barh([0], [lock_ms], color=RED, label=f"quota advisory lock ({lock_ms:.1f} ms)")
ax.barh([0], [other_ms], left=[lock_ms], color=BLUE, label=f"other SQL ({other_ms:.1f} ms)")
ax.set_yticks([])
ax.set_xlabel("DB execution time per order (ms)")
ax.set_title("~53 ms DB time per order, 4 workers / 50 concurrency")
ax.legend(frameon=False, loc="upper right")
ax.set_xlim(0, 55)
ax.text(lock_ms / 2, 0, "87%", ha="center", va="center", color="white", fontsize=11, fontweight="bold")
style_axes(ax)
fig.tight_layout()
save(fig, "fig_db_breakdown.png")

# 4. Hotspots: throughput and p95
hs = [1, 2, 4]
hs_tp20 = [31.665, 28.992, 30.019]
hs_tp50 = [26.920, 25.578, 31.004]
hs_p9520 = [643.9, 728.6, 699.6]
hs_p9550 = [1855.4, 2227.7, 1633.3]

fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
positions = [0, 1, 2]
width = 0.35
for ax, v20, v50, title, ylabel in [
    (axes[0], hs_tp20, hs_tp50, "Throughput vs hot events", "orders/s"),
    (axes[1], hs_p9520, hs_p9550, "p95 vs hot events", "p95 (ms)"),
]:
    ax.bar([p - width / 2 for p in positions], v20, width, color=BLUE,
           label="concurrency 20")
    ax.bar([p + width / 2 for p in positions], v50, width, color=ORANGE,
           label="concurrency 50")
    ax.set_xticks(positions)
    ax.set_xticklabels(["1", "2", "4"])
    ax.set_xlabel("number of hot events/quotas")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    style_axes(ax)
    ax.legend(frameon=False)
    if ax is axes[0]:
        ax.set_ylim(0, 36)
    else:
        ax.set_ylim(0, 2500)
fig.tight_layout()
save(fig, "fig_hotspots.png")

# 5. Lock wait with 1 vs 4 hotspots
fig, ax = plt.subplots(figsize=(7.2, 2.2))
labels = ["1 hotspot\n(20 concurrency)", "4 hotspots\n(50 concurrency)"]
vals = [41.68, 0.26]
bars = ax.bar(labels, vals, color=[RED, GREEN], width=0.5)
for bar, v in zip(bars, vals):
    ax.text(bar.get_x() + bar.get_width() / 2, v + 1.2, f"{v:.2f} ms", ha="center", fontsize=10)
ax.set_ylabel("advisory-lock mean (ms)")
ax.set_title("Splitting hotspots removes lock wait (~160x lower)")
ax.set_ylim(0, 50)
style_axes(ax)
fig.tight_layout()
save(fig, "fig_hotspot_lock.png")

# 6. CPU at 4 hotspots / 50 concurrency
fig, ax = plt.subplots(figsize=(7.2, 2.3))
app = 4.0
db = 3.0
ax.barh(["4 hotspots\n50 concurrency"], [app], color=BLUE, label="pretix (app)")
ax.barh(["4 hotspots\n50 concurrency"], [db], left=[app], color=ORANGE, label="PostgreSQL")
ax.axvline(8, color=RED, linestyle="--", linewidth=1, label="8 vCPU")
ax.text(app / 2, 0, "~4.0", ha="center", va="center", color="white", fontweight="bold")
ax.text(app + db / 2, 0, "~3.0", ha="center", va="center", color="white", fontweight="bold")
ax.set_xlim(0, 8.8)
ax.set_xlabel("CPU cores")
ax.set_title("CPU becomes the ceiling after removing the hot-quota lock")
ax.legend(frameon=False, loc="upper right", ncol=3, fontsize=8)
style_axes(ax)
fig.tight_layout()
save(fig, "fig_cpu.png")

# 7. Config A/B
fig, axes = plt.subplots(1, 2, figsize=(8.5, 3.2))
labels = ["defaults", "tuned"]
tp = [27.75, 27.70]
p95 = [724.8, 732.5]
axes[0].bar(labels, tp, color=[BLUE, GRAY], width=0.55)
for i, v in enumerate(tp):
    axes[0].text(i, v + 0.6, f"{v:.2f}", ha="center")
axes[0].set_ylim(0, 32)
axes[0].set_ylabel("orders/s")
axes[0].set_title("Throughput")
style_axes(axes[0])
axes[1].bar(labels, p95, color=[BLUE, GRAY], width=0.55)
for i, v in enumerate(p95):
    axes[1].text(i, v + 10, f"{v:.0f} ms", ha="center")
axes[1].set_ylim(0, 900)
axes[1].set_ylabel("p95 (ms)")
axes[1].set_title("p95")
style_axes(axes[1])
fig.suptitle("Conservative PostgreSQL tuning: no meaningful gain", y=1.02)
fig.tight_layout()
save(fig, "fig_config_ab.png")

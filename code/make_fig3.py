# -*- coding: utf-8 -*-
"""fig3_results.png 的可复现生成脚本（论文二 Fig. 3）。

原生成器（temp_scripts/fig3_v2.py）已丢失，本脚本按交付图的版式重建：
  (a) A 类能量在碳强度轴上的累积分布，读出低三分位占比 30.8 / 43.8 / 54.5%
  (b) 逐 30 min 时段的碳节省（vs FIFO），按强度三分位分组，标注组内合计

数据全部来自 carbon_sim 的逐作业/逐时段记录，输出 600 dpi、尺寸与原件一致。
用法：python experiments/carbon_sim/make_fig3.py
"""
import csv
import io
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator

BASE = os.path.dirname(os.path.abspath(__file__))
N, H, PUE, P_IDLE, P_MAX = 1440, 0.5, 1.40, 0.40, 1.00
U = {"A": 0.85, "B": 0.75, "C": 0.50}
POLS = [("fifo", "FIFO", "#9a9a9a"),
        ("time_aware", "Time-aware", "#3b6ea5"),
        ("carbon_aware", "Carbon-aware", "#2f7d46")]

EF = [None] * N
for row in csv.DictReader(io.open(os.path.join(BASE, "uk_ci_2025-11.csv"), encoding="utf-8")):
    f = row["from"]
    if f[:7] != "2025-11":
        continue
    d, h, m = int(f[8:10]), int(f[11:13]), int(f[14:16])
    EF[(d - 1) * 48 + h * 2 + (1 if m >= 30 else 0)] = float(row["gco2_per_kwh"])

srt = sorted(EF)
T1, T2 = srt[N // 3], srt[2 * N // 3]


def a_energy_by_slot(pol):
    """A 类作业在每个时段的设施能耗 kWh。"""
    e = [0.0] * N
    p = P_IDLE + U["A"] * (P_MAX - P_IDLE)
    with io.open(os.path.join(BASE, "jobs_%s.csv" % pol), encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["cls"] != "A":
                continue
            nodes, start, dur = int(r["nodes"]), int(r["start_slot"]), int(r["dur_slots"])
            for s in range(start, start + dur):
                e[s] += nodes * p * H * PUE
    return e


def cumulative(e):
    """按碳强度排序后的累积能量份额曲线，返回 (ef 网格, 累积份额 %)。"""
    order = sorted(range(N), key=lambda s: EF[s])
    tot = sum(e)
    xs, ys, acc = [], [], 0.0
    for s in order:
        acc += e[s]
        xs.append(EF[s])
        ys.append(acc / tot * 100.0)
    return xs, ys


def read_low_share(e):
    return sum(v for v, ef in zip(e, EF) if ef <= T1) / sum(e) * 100.0


# ---------------------------------------------------------------- 绘图
plt.rcParams.update({"font.family": "DejaVu Sans", "axes.linewidth": 0.7,
                     "xtick.major.width": 0.7, "ytick.major.width": 0.7})
fig = plt.figure(figsize=(3.227, 2.44), dpi=600)
gs = fig.add_gridspec(2, 1, height_ratios=[1.0, 1.0], hspace=0.58,
                      left=0.205, right=0.985, top=0.945, bottom=0.165)
ax = fig.add_subplot(gs[0])
ax2 = fig.add_subplot(gs[1])

ax.axvspan(0, T1, color="#e7f1e2", zorder=0)
for pol, label, color in POLS:
    e = a_energy_by_slot(pol)
    share = read_low_share(e)
    xs, ys = cumulative(e)
    ax.plot(xs, ys, color=color, lw=1.5, solid_capstyle="round",
            label="%s  %.1f%%" % (label, share), zorder=3)
    y_at = sum(v for v, ef in zip(e, EF) if ef <= T1) / sum(e) * 100.0
    ax.plot([T1], [y_at], "o", ms=2.6, mfc="white", mec=color, mew=1.0, zorder=4)
ax.axvline(T1, color="#c8791a", lw=0.9, ls=(0, (4, 2.5)), zorder=2)
ax.set_xlim(0, 262)
ax.set_ylim(0, 103)
ax.set_yticks([0, 50, 100])
ax.xaxis.set_major_locator(MultipleLocator(50))
ax.set_xlabel("Grid intensity EF (gCO$_2$/kWh)", fontsize=6.4, labelpad=2.5)
ax.set_ylabel("Cumulative share (%)", fontsize=6.0, labelpad=2.0)
ax.tick_params(labelsize=6, length=2.2, pad=1.5)
ax.set_title("(a)  Where the deferrable energy lands", fontsize=7.0, fontweight="bold", pad=4)
ax.text(T1 + 7, 9, "lowest\ntercile %g" % T1, color="#c8791a", fontsize=5.8,
        ha="left", va="bottom", linespacing=1.25)
leg = ax.legend(loc="center right", bbox_to_anchor=(1.0, 0.46), fontsize=5.9,
                frameon=False, handlelength=1.1,
                handletextpad=0.45, labelspacing=0.32, borderaxespad=0.2)
leg.set_zorder(5)
for spine in ("top", "right"):
    ax.spines[spine].set_visible(True)

# ---- (b) 逐时段节省
sf = list(csv.DictReader(io.open(os.path.join(BASE, "slots_fifo.csv"), encoding="utf-8")))
sc = list(csv.DictReader(io.open(os.path.join(BASE, "slots_carbon_aware.csv"), encoding="utf-8")))
diff = [float(a["carbon_kg"]) - float(b["carbon_kg"]) for a, b in zip(sf, sc)]
groups = [("low EF", [d for d, ef in zip(diff, EF) if ef <= T1]),
          ("mid EF", [d for d, ef in zip(diff, EF) if T1 < ef <= T2]),
          ("high EF", [d for d, ef in zip(diff, EF) if ef > T2])]

rng = [0.5163, -0.2731, 0.8842]  # 固定抖动种子，保证图可复现
for i, ((name, vals), seed) in enumerate(zip(groups, rng), 1):
    xs = [i + seed * (((k * 37) % 100) / 100.0 - 0.5) for k in range(len(vals))]
    ax2.scatter(xs, vals, s=1.6, color="#2f7d46", alpha=0.32, linewidths=0, zorder=2)
    sv = sorted(vals)
    n = len(sv)
    q1, med, q3 = sv[n // 4], sv[n // 2], sv[3 * n // 4]
    ax2.vlines(i, q1, q3, color="#2f7d46", lw=1.5, zorder=4)
    ax2.hlines(med, i - 0.17, i + 0.17, color="#2f7d46", lw=1.4, zorder=4)
    ax2.text(i, 2.42, "%+d kg" % round(sum(vals)), color="#c8791a", fontsize=6.6,
             fontweight="bold", ha="center", va="bottom")

ax2.axhline(0, color="#8c8c8c", lw=0.8, zorder=1)
ax2.set_xlim(0.4, 3.6)
ax2.set_ylim(-2.7, 3.05)
ax2.set_yticks([-2, -1, 0, 1, 2])
ax2.set_xticks([1, 2, 3])
ax2.set_xticklabels([g[0] for g in groups])
ax2.set_ylabel("Carbon saved vs FIFO\nper slot (kg)", fontsize=6.4, labelpad=2.5)
ax2.tick_params(labelsize=6, length=2.2, pad=1.5)
ax2.set_title("(b)  Where the saving comes from", fontsize=7.0, fontweight="bold", pad=4)
ax2.text(0.5, -0.36, "dot = one 30-min slot; box = IQR; orange = group total",
         transform=ax2.transAxes, ha="center", va="top", fontsize=5.9, color="#5f5f5f")

out = os.path.join(BASE, "fig3_results.png")
fig.savefig(out, dpi=600, facecolor="white")
print("已写出", out)
print("低三分位占比:", ", ".join("%s %.2f%%" % (l, read_low_share(a_energy_by_slot(p)))
                                for p, l, _ in POLS))
print("分带合计:", ", ".join("%s %+.1f kg" % (n, sum(v)) for n, v in groups))

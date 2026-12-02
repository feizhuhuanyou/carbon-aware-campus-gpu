# -*- coding: utf-8 -*-
"""fig5_robustness.png 的可复现生成脚本（论文二 Fig. 5）。

原生成器已丢失，按交付版式重建：
  (a) 减排幅度 vs 月度离散度（CV）：无关系，r = −0.31
  (b) 减排幅度 vs 24 h 预算内可及对比度：近线性，r = +0.94；
      每个点旁边标出该月的“预算内最优”（短横线），二者重合即“没有剩余空间”

数字来自 robustness_months.csv 与 ceiling_incremental.json。
用法：python experiments/carbon_sim/make_fig5.py
"""
import csv
import io
import json
import math
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE = os.path.dirname(os.path.abspath(__file__))
LBL = {"2025-01": "Jan", "2025-03": "Mar", "2025-05": "May", "2025-07": "Jul",
       "2025-08": "Aug", "2025-10": "Oct", "2025-11": "Nov"}

rows = list(csv.DictReader(io.open(os.path.join(BASE, "robustness_months.csv"), encoding="utf-8")))
D = {m["month"]: m for m in json.load(
    io.open(os.path.join(BASE, "ceiling_incremental.json"), encoding="utf-8"))["months"]}
cv = [float(r["cv"]) for r in rows]
rho = [float(r["rho"]) for r in rows]
ach = [float(r["achieved"]) for r in rows]
ceil = [D[r["month"]]["budget_pct"] for r in rows]


def pearson(x, y):
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    return sxy / math.sqrt(sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))


R_A, R_B = pearson(cv, ach), pearson(rho, ach)

plt.rcParams.update({"font.family": "DejaVu Sans", "axes.linewidth": 0.8})
fig = plt.figure(figsize=(3.30, 2.55), dpi=600)
gs = fig.add_gridspec(2, 1, hspace=0.72, left=0.185, right=0.975, top=0.93, bottom=0.115)

# ---------------- (a) 离散度不管用
ax = fig.add_subplot(gs[0])
ax.axhspan(5, 6.6, color="#fbe9e7", zorder=0)
ax.axhline(5, color="#c00000", lw=0.9, ls=(0, (3, 2)))
ax.text(0.335, 5.12, "pre-specified 5% line", color="#c00000", fontsize=5.0, va="bottom")
ax.scatter(cv, ach, s=9, color="#3b6ea5", zorder=3, linewidths=0)
for x, y, m in zip(cv, ach, [r["month"] for r in rows]):
    if m == "2025-10":
        ax.annotate(LBL[m], (x, y), textcoords="offset points", xytext=(3.5, 2.5),
                    fontsize=4.8, color="#2a2a2a")
    elif m == "2025-07":
        ax.annotate(LBL[m], (x, y), textcoords="offset points", xytext=(3.5, 2.5),
                    fontsize=4.8, color="#2a2a2a")
    elif m == "2025-05":
        ax.annotate(LBL[m], (x, y), textcoords="offset points", xytext=(3.5, 2.5),
                    fontsize=4.8, color="#2a2a2a")
    elif m == "2025-11":
        ax.annotate(LBL[m], (x, y), textcoords="offset points", xytext=(3.5, -7.5),
                    fontsize=4.8, color="#1f4e79", fontweight="bold")
ax.set_xlim(0.32, 0.55)
ax.set_ylim(0, 6.6)
ax.set_yticks([0, 2, 4, 6])
ax.set_xlabel("Monthly dispersion of carbon intensity (CV)", fontsize=5.6, labelpad=1.5)
ax.set_ylabel("Total carbon\nreduction vs FIFO (%)", fontsize=5.6, labelpad=2)
ax.tick_params(labelsize=5.2, length=2.0, pad=1.2)
ax.text(0.97, 0.06, "r = %+.2f" % R_A, transform=ax.transAxes, ha="right", va="bottom",
        fontsize=5.6, color="#2a2a2a")
ax.set_title("(a)  Dispersion does not predict the saving", fontsize=6.6,
             fontweight="bold", pad=4)

# ---------------- (b) 预算内可及对比度
ax2 = fig.add_subplot(gs[1])
ax2.axhline(5, color="#c00000", lw=0.9, ls=(0, (3, 2)))
ax2.scatter(rho, ceil, marker="_", s=42, color="#9a9a9a", linewidths=0.9,
            zorder=2, label="budget-feasible optimum")
ax2.scatter(rho, ach, s=9, color="#2f7d46", zorder=3, linewidths=0, label="achieved")
for x, y, m in zip(rho, ach, [r["month"] for r in rows]):
    if m == "2025-01":
        ax2.annotate(LBL[m], (x, y), textcoords="offset points", xytext=(-2.0, 4.0),
                     fontsize=4.8, color="#2a2a2a", ha="right")
    elif m == "2025-10":
        ax2.annotate(LBL[m], (x, y), textcoords="offset points", xytext=(2.5, -7.0),
                     fontsize=4.8, color="#2a2a2a")
    elif m == "2025-05":
        ax2.annotate(LBL[m], (x, y), textcoords="offset points", xytext=(3.0, -1.5),
                     fontsize=4.8, color="#2a2a2a")
    elif m == "2025-11":
        ax2.annotate(LBL[m], (x, y), textcoords="offset points", xytext=(3.0, 4.0),
                     fontsize=4.8, color="#1f4e79", fontweight="bold")
ax2.set_xlim(0.095, 0.235)
ax2.set_ylim(0, 6.6)
ax2.set_yticks([0, 2, 4, 6])
ax2.set_xticks([0.10, 0.15, 0.20])
ax2.set_xlabel("Contrast reachable inside the 24 h budget ($\\rho$)", fontsize=5.6, labelpad=1.5)
ax2.set_ylabel("Total carbon\nreduction vs FIFO (%)", fontsize=5.6, labelpad=2)
ax2.tick_params(labelsize=5.2, length=2.0, pad=1.2)
ax2.text(0.97, 0.06, "r = %+.2f" % R_B, transform=ax2.transAxes, ha="right", va="bottom",
         fontsize=5.6, color="#2a2a2a")
ax2.legend(loc="upper left", fontsize=4.6, frameon=False, handletextpad=0.4,
           borderaxespad=0.15, labelspacing=0.25, markerscale=1.1)
ax2.set_title("(b)  What the budget can reach, it reaches", fontsize=6.6,
              fontweight="bold", pad=4)

out = os.path.join(BASE, "fig5_robustness.png")
fig.savefig(out, dpi=600, facecolor="white")
print("已写出", out)
print("  r(CV) = %+.3f ｜ r(contrast) = %+.3f" % (R_A, R_B))
print("  achieved vs ceiling 最大差 %.2f pts" % max(abs(a - c) for a, c in zip(ach, ceil)))

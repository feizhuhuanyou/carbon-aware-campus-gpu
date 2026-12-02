# -*- coding: utf-8 -*-
"""fig4_attribution.png 的可复现生成脚本（论文二 Fig. 4）。

(a) 设施能耗的四个部件（按占全月设施能耗的比例）：未占用节点空闲、运行节点空闲底座、
    可移动增量（A+B）、推理增量（C）
(b) 这些可移动增量能换回多少碳：无预算的完美平移 13.0%、24 h+6 h 预算内 3.3%（即实际
    达成），以及预注册的 5% 判定线

数字全部由逐作业记录与 ceiling_incremental.json 重算，不手写；Arial、无上/右边框、
无网格、直接标注而非图例。
用法：python experiments/carbon_sim/make_fig4.py
"""
import csv
import io
import json
import os
from decimal import Decimal, ROUND_HALF_UP

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE = os.path.dirname(os.path.abspath(__file__))
D = json.load(io.open(os.path.join(BASE, "ceiling_incremental.json"), encoding="utf-8"))
NOV = D["nov"]

N, H, PUE, P_IDLE, P_MAX = 1440, 0.5, 1.40, 0.40, 1.00
U = {"A": 0.85, "B": 0.75, "C": 0.50}
J = [{"cls": r["cls"], "nodes": int(r["nodes"]), "start": int(r["start_slot"]),
      "dur": int(r["dur_slots"])}
     for r in csv.DictReader(io.open(os.path.join(BASE, "jobs_fifo.csv"), encoding="utf-8"))]

busy = [0] * N
for j in J:
    for t in range(j["start"], j["start"] + j["dur"]):
        busy[t] += j["nodes"]
idle_e = sum(max(0, 64 - b) * P_IDLE * H * PUE for b in busy)
run_base_e = sum(j["nodes"] * P_IDLE * j["dur"] * H * PUE for j in J)
mov_e = sum(j["nodes"] * U[j["cls"]] * (P_MAX - P_IDLE) * j["dur"] * H * PUE
            for j in J if j["cls"] in ("A", "B"))
c_e = sum(j["nodes"] * U[j["cls"]] * (P_MAX - P_IDLE) * j["dur"] * H * PUE
          for j in J if j["cls"] == "C")
tot_e = idle_e + run_base_e + mov_e + c_e
pct = lambda x: x / tot_e * 100
r1 = lambda x: float(Decimal(str(x)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))

PERFECT, BUDGET = r1(NOV["perfect_AB_pct"]), r1(NOV["budget_AB_pct"])

C_UNOCC, C_RUNIDLE, C_MOV, C_INF = "#5f5f5f", "#a6a6a6", "#1f4e79", "#cadcee"
C_LINE = "#b03a2e"

plt.rcParams.update({
    "font.family": ["Arial", "DejaVu Sans"],
    "font.size": 5.6,
    "axes.linewidth": 0.5,
    "xtick.major.width": 0.5,
    "xtick.major.size": 1.8,
})

fig = plt.figure(figsize=(3.40, 1.46), dpi=600)
gs = fig.add_gridspec(2, 1, height_ratios=[1.00, 0.60],
                      left=0.205, right=0.982, top=0.905, bottom=0.175, hspace=0.80)

# ============================================================ (a) 能耗构成
ax = fig.add_subplot(gs[0])
rows_a = [("unoccupied idle", pct(idle_e), C_UNOCC, "white", "bold"),
          ("running idle base", pct(run_base_e), C_RUNIDLE, "#1a1a1a", "normal"),
          ("movable A+B", pct(mov_e), C_MOV, "white", "bold"),
          ("inference", pct(c_e), C_INF, "#12314f", "normal")]
for i, (lab, val, col, tc, fw) in enumerate(rows_a):
    y = len(rows_a) - 1 - i
    ax.barh(y, val, height=0.62, color=col, edgecolor="none")
    if val < 2:          # 0.7% 的条几乎不可见，把数值并入左侧标签以免看成刻度
        continue
    ax.text(val + 0.9, y, "%.1f%%" % val, va="center", ha="left", fontsize=5.8,
            color="#1a1a1a", fontweight=fw)
labels_a = ["%s (%.1f%%)" % (r[0], r[1]) if r[1] < 2 else r[0] for r in rows_a]
ax.set_yticks(range(len(rows_a)))
ax.set_yticklabels(labels_a[::-1], fontsize=5.6)
ax.set_xlim(0, 78)
ax.set_ylim(-0.6, len(rows_a) - 0.4)
ax.set_xticks([0, 20, 40, 60])
ax.tick_params(axis="x", labelsize=5.4, pad=1.2)
ax.tick_params(axis="y", length=0, pad=1.5)
ax.set_xlabel("share of facility energy (%)", fontsize=5.6, labelpad=1.2)
for s in ("top", "right"):
    ax.spines[s].set_visible(False)
fig.text(0.012, 0.975, "(a)", fontsize=6.6, fontweight="bold", va="top", ha="left")

# ============================================================ (b) 能换回多少碳
ax2 = fig.add_subplot(gs[1])
rows_b = [("perfect shift", PERFECT, "#9dc3e6", "#12314f"),
          ("24 h budget", BUDGET, C_MOV, "white")]
for i, (lab, val, col, tc) in enumerate(rows_b):
    y = 1 - i
    ax2.barh(y, val, height=0.56, color=col, edgecolor="none")
    ax2.text(val + 0.22, y, "%.1f%%" % val, va="center", ha="left", fontsize=5.8,
             color="#1a1a1a")
ax2.axvline(5.0, color=C_LINE, lw=0.7, ls=(0, (3, 1.6)), zorder=0)
ax2.text(5.18, -0.40, "5% rule", color=C_LINE, fontsize=5.3, ha="left", va="center")
ax2.set_yticks([1, 0])
ax2.set_yticklabels([r[0] for r in rows_b], fontsize=5.8)
ax2.set_xlim(0, 15.0)
ax2.set_ylim(-0.62, 1.55)
ax2.set_xticks([0, 5, 10])
ax2.tick_params(axis="x", labelsize=5.4, pad=1.2)
ax2.tick_params(axis="y", length=0, pad=1.5)
ax2.set_xlabel("carbon reduction vs FIFO (%)", fontsize=5.6, labelpad=1.4)
for s in ("top", "right"):
    ax2.spines[s].set_visible(False)
fig.text(0.012, 0.455, "(b)", fontsize=6.6, fontweight="bold", va="top", ha="left")

out = os.path.join(BASE, "fig4_attribution.png")
fig.savefig(out, dpi=600, facecolor="white")
print("已写出", out)
print("  (a) 未占用 %.1f%% / 运行底座 %.1f%% / 可移动 %.1f%% / 推理 %.1f%%（合计 %.1f%%，%d kWh）"
      % (pct(idle_e), pct(run_base_e), pct(mov_e), pct(c_e),
         pct(idle_e) + pct(run_base_e) + pct(mov_e) + pct(c_e), round(tot_e)))
print("  (b) 完美平移 %.2f%% ｜ 预算内 %.2f%%（实际 %.2f%%）｜ 判定线 5%%"
      % (PERFECT, BUDGET, NOV["achieved_pct"]))

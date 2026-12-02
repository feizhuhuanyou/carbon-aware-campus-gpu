# -*- coding: utf-8 -*-
"""fig1_framework.png / fig1.pdf 的生成脚本（论文二 Fig. 1）。

v4 "One ledger, two readings" 版（2026-12）：
  一根条 = FIFO 基线（seed 42）设施能耗份额，100% = 31,378 kWh。
  上括号：记账读法  E_idle（未占用节点 67.5%）| 作业账 Σ_j E_j（32.5% = 14.7 运行节点
  空闲基底 + 17.1 A/B + 0.7 class C；运行节点的空闲基底随 III-A3 归入作业脚印）。
  下括号：调度读法  固定底座 82.2% | 可移动 17.1%（A + B，预算内）。
  强调色只给可移动段（橙），其余灰阶，黑白打印可分；Times 系字体，正文 ≥7 pt。
  同时输出矢量 fig1.pdf（fonttype 42 嵌入字体）供 release。

数据核对（scripts/check/verify_paper2.py 独立重算）：
  67.5 / 14.7 / 17.1 / 0.7 均来自 jobs_fifo.csv 逐作业记录；
  3,971.6 kg = results.json["fifo"]["carbon_kg"]。

用法：python experiments/carbon_sim/make_fig1.py
"""
import os

import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

mpl.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Times New Roman", "Times", "STIXGeneral", "DejaVu Serif"],
    "mathtext.fontset": "stix",
    "font.size": 8,
    "pdf.fonttype": 42, "ps.fonttype": 42,
})
INK, MID, LIGHT = "#222222", "#6B7580", "#C3CAD1"
ACC, CC, BOX = "#1F4E79", "#8FB0D0", "#F2F4F7"
CCD = "#4F7FB0"                # class C 引线/文字：CC 的较深版本，保证可读

BASE = os.path.dirname(os.path.abspath(__file__))

fig = plt.figure(figsize=(7.20, 2.42))
ax = fig.add_axes([0.004, 0.004, 0.992, 0.992])
ax.set_xlim(0, 100)
ax.set_ylim(0, 40)
ax.axis("off")

S = 0.72                       # 100% 能量 -> 72 x 单位，右侧留给两种读法的注记
X = lambda p: p * S

# ---- 顶部：四个等大输入块，汇到一条线再指向条（同一批采样数据）----
chips = [("Node power", "P(t), 30 min"), ("Scheduler log", "636 jobs"),
         ("Grid factor", "1,440 values"), ("Computation", "code version")]
cw, gap, cy0, ch = 16.5, 2.0, 32.6, 6.2
cx_list = []
for i, (t, d) in enumerate(chips):
    x = i * (cw + gap)
    cx = x + cw / 2
    cx_list.append(cx)
    ax.add_patch(FancyBboxPatch((x, cy0), cw, ch,
                                boxstyle="round,pad=0,rounding_size=0.8",
                                fc=BOX, ec=MID, lw=0.7))
    ax.text(cx, cy0 + ch - 1.0, t, ha="center", va="top", fontweight="bold")
    ax.text(cx, cy0 + ch - 3.4, d, ha="center", va="top", fontsize=7.5)
    ax.plot([cx, cx], [cy0, 30.4], color=MID, lw=0.7)
ax.plot([cx_list[0], cx_list[-1]], [30.4, 30.4], color=MID, lw=0.7)
ax.annotate("", xy=(X(50), 27.4), xytext=(X(50), 30.4),
            arrowprops=dict(arrowstyle="-|>", lw=0.8, color=MID))

# ---- 一根条：四种能量成分 ----
by, bh = 13.0, 7.0
segs = [(0, 67.5, MID, "67.5%\nunoccupied idle", "white", 8),
        (67.5, 82.2, LIGHT, "14.7%\nidle base,\nrunning nodes", INK, 7),
        (82.2, 99.3, ACC, "17.1%\nA + B jobs", "white", 8),
        (99.3, 100.0, CC, "", "white", 7)]
for a, b, c, lab, tc, fs in segs:
    ax.add_patch(Rectangle((X(a), by), X(b) - X(a), bh, fc=c, ec="white", lw=0.8))
    if lab:
        ax.text(X((a + b) / 2), by + bh / 2, lab, ha="center", va="center",
                color=tc, fontsize=fs, linespacing=1.15,
                fontweight="bold" if tc == "white" else "normal")


def bracket(p0, p1, y, above):
    x0, x1 = X(p0) + 0.25, X(p1) - 0.25
    t = -0.7 if above else 0.7
    ax.plot([x0, x0, x1, x1], [y + t, y, y, y + t], color=INK, lw=0.9,
            solid_capstyle="butt")


# ---- 上括号：记账读法 ----
bracket(0, 67.5, 21.9, True)
bracket(67.5, 100, 21.9, True)
ax.text(X(33.75), 22.6, r"$E_{\mathrm{idle}}$" + "\nunoccupied nodes",
        ha="center", va="bottom", linespacing=1.15)
ax.text(X(83.75), 22.6, r"$\Sigma_j\,E_j$" + "\njob ledger",
        ha="center", va="bottom", linespacing=1.15)

# ---- 下括号：调度读法 ----
bracket(0, 82.2, 11.3, False)
bracket(82.2, 99.3, 11.3, False)
ax.text(X(41.1), 10.5, "Fixed node base 82.2%", ha="center", va="top",
        fontweight="bold")
ax.text(X(41.1), 8.7, "unoccupied idle + idle base of running nodes",
        ha="center", va="top", fontsize=7.5)
ax.text(X(90.75), 10.5, "Movable 17.1%", ha="center", va="top",
        fontweight="bold")
ax.text(X(90.75), 8.7, "classes A and B,\nwithin budgets", ha="center", va="top",
        fontsize=7.5, linespacing=1.15)

# ---- class C 细条（0.7%）引线 ----
ax.plot([X(100) + 0.1, 73.6], [16.5, 16.5], color=CCD, lw=0.6)
ax.text(74.0, 16.5, "class C 0.7%", color=CCD, fontweight="bold",
        fontsize=7.5, va="center")

ax.text(0, 1.0, "Bar: share of FIFO facility energy (31,378 kWh = 100%)",
        fontsize=7.5, style="italic", color="#444444", va="bottom")

# ---- 右侧：两种读法的注记，公式在右上 ----
xr = 75.5
ax.text(xr, 39.4, "Accounting reading", fontweight="bold", va="top")
ax.text(xr, 36.2, r"$\Sigma_j\,E_j\;+\;E_{\mathrm{idle}}$", fontsize=10, va="top")
ax.text(xr, 32.6, r"$=\ 3{,}971.6$ kg CO$_2$", fontsize=10, va="top")
ax.text(xr, 29.0, "two lines of account,\nclosing on the same\nsampled data",
        fontsize=7.5, style="italic", color="#444444", va="top", linespacing=1.2)
ax.text(xr, 11.3, "Scheduling reading", fontweight="bold", va="top")
ax.text(xr, 9.2, "class C and the fixed base\nnever move; amortizing idle\n"
        "would hide the slice that does.",
        fontsize=7.5, va="top", linespacing=1.2)

fig.savefig(os.path.join(BASE, "fig1.pdf"))
fig.savefig(os.path.join(BASE, "fig1_framework.png"), dpi=600, facecolor="white")
print("已写出 fig1.pdf 与 fig1_framework.png")

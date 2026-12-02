# -*- coding: utf-8 -*-
"""fig2_ci.png 的可复现生成脚本（论文二 Fig. 2）。

原生成器已丢失，按交付版式重建；与旧版的两处差别：
  1) 去掉图内标题 “the scheduling environment”（与 Fig. 3/4/5 的标题大小写风格不一致，
     而且图注已经说明这是调度环境），改为只保留坐标与标注；
  2) “1,440 measured slots” 从贴着色带的右下角移到左上角空白处，避免与带边挤压。

用法：python experiments/carbon_sim/make_fig2.py
"""
import csv
import io
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker
from datetime import datetime, timedelta

BASE = os.path.dirname(os.path.abspath(__file__))
N = 1440

rows = []
for r in csv.DictReader(io.open(os.path.join(BASE, "uk_ci_2025-11.csv"), encoding="utf-8")):
    f = r["from"]
    if f[:7] != "2025-11":
        continue
    d, h, m = int(f[8:10]), int(f[11:13]), int(f[14:16])
    idx = (d - 1) * 48 + h * 2 + (1 if m >= 30 else 0)
    if idx < N:
        rows.append((idx, float(r["gco2_per_kwh"])))
rows.sort()
t = [datetime(2025, 11, 1) + timedelta(hours=i * 0.5) for i, _ in rows]
v = [x for _, x in rows]
srt = sorted(v)
T1 = srt[N // 3]
mean = sum(v) / len(v)

plt.rcParams.update({"font.family": "DejaVu Sans", "axes.linewidth": 0.8})
fig, ax = plt.subplots(figsize=(3.45, 1.50), dpi=600)
fig.subplots_adjust(left=0.145, right=0.985, top=0.965, bottom=0.205)

ax.axhspan(0, T1, color="#e7f1e2", zorder=0)
ax.plot(t, v, color="#2b4a6f", lw=0.65, zorder=3)
ax.axhline(T1, color="#c8791a", ls=(0, (4, 2.5)), lw=0.85, zorder=2)
ax.set_ylim(0, 272)
ax.set_yticks([0, 50, 100, 150, 200, 250])
ax.set_xlim(t[0], t[-1])
ax.xaxis.set_major_locator(mdates.DayLocator(bymonthday=[1, 8, 15, 22, 29]))
ax.xaxis.set_major_formatter(
    matplotlib.ticker.FuncFormatter(lambda x, pos: "Nov %d" % mdates.num2date(x).day))
ax.set_ylabel("Carbon intensity\n(gCO$_2$/kWh)", fontsize=6.2, labelpad=2.2)
ax.set_xlabel("November 2025, half-hourly slots (UTC)", fontsize=6.2, labelpad=2.2)
ax.tick_params(labelsize=5.8, length=2.2, pad=1.6)

# 均值参考线（细灰点线），标签放在左端上方
ax.axhline(mean, color="#9a9a9a", ls=(0, (1, 2)), lw=0.6, zorder=1)
ax.text(t[0], mean + 5, "mean %d" % round(mean), fontsize=5.4, color="#6a6a6a",
        va="bottom", ha="left")
# 阈值标注放右侧，避开曲线密集区
ax.text(t[int(len(t) * 0.02)], 14, "lowest tercile\n%g gCO$_2$/kWh" % T1,
        color="#c8791a", fontsize=5.6, va="bottom", ha="left", linespacing=1.25)
ax.text(t[int(len(t) * 0.98)], 262, "%s measured slots" % "{:,}".format(len(v)),
        fontsize=5.4, color="#6a6a6a", va="top", ha="right")

out = os.path.join(BASE, "fig2_ci.png")
fig.savefig(out, dpi=600, facecolor="white")
print("已写出", out)
print("  min %g  max %g  mean %.1f  tercile %g  槽数 %d" % (min(v), max(v), mean, T1, len(v)))

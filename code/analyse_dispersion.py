# -*- coding: utf-8 -*-
"""离散度稳健性：对每个月度实测序列，量化「可被 24h 预算利用的对比度」。

为什么需要这个脚本：
  7 个月跑完发现，减排幅度与「月度变异系数 CV」并不同步——
  2025-10 的 CV 最高（0.524）却减排最低（2.17%），
  2025-07 的 CV 最低（0.334）却减排 3.48%。
  假设：24h 延迟预算只能利用**日内**波动，无法利用跨日（天气过程）波动；
  因此真正决定减排的是「预算窗口内的可及对比度」，不是全月离散度。

本脚本对每个 A 类作业计算：
  rho_j = 1 - (预算窗口内最优时段的平均 EF) / (FIFO 自然时段的平均 EF)
及其能量加权均值 rho，并给出「预算内理想天花板」（不限容量）。

只读既有数据与既有模拟参数，不重跑调度（调度结果取自 results_<月>.json）。
"""
import csv
import io
import json
import math
import os
import random

BASE = r"D:/猪的课题研究/人机结合冲顶刊/experiments/carbon_sim"
N_SLOTS, SLOT_H, N_NODES = 1440, 0.5, 64
P_IDLE, P_MAX, PUE = 0.40, 1.00, 1.40
U_A, NODES_A, DUR_A, DEFER_A, N_A = 0.85, 8, (8.0, 16.0), 24.0, 60
DAYS = 30
P_A = P_IDLE + U_A * (P_MAX - P_IDLE)

MONTHS = ["2025-01", "2025-03", "2025-04", "2025-05", "2025-06", "2025-07",
          "2025-08", "2025-09", "2025-10", "2025-11", "2025-12"]   # 2025-02 只有 28 天，凑不满 30 天负载


def load_ef(path, n_slots=N_SLOTS):
    rows = list(csv.DictReader(io.open(path, encoding="utf-8")))
    rows.sort(key=lambda r: r["from"])
    months = [r["from"][:7] for r in rows]
    dom = max(set(months), key=months.count)
    vals = [float(r["gco2_per_kwh"]) for r in rows if r["from"][:7] == dom]
    return vals[:n_slots]


def build_a_jobs():
    """仅重建 A 类作业（随机数消费顺序与 simulate.py 一致：先 A，再 B，再 C）。"""
    random.seed(42)
    a = []
    for k in range(N_A):
        day = k // 3
        hour = random.choice([7.0, 13.0, 19.0]) + random.uniform(-1.0, 1.0)
        dur_h = random.uniform(*DUR_A)
        a.append({"arr": int((day * 24 + hour) / SLOT_H), "dur_h": dur_h})
    return a


A_JOBS = build_a_jobs()


def analyse(ym):
    ef = load_ef(os.path.join(BASE, "uk_ci_%s.csv" % ym))
    res = json.load(io.open(os.path.join(BASE, "results_%s.json" % ym), encoding="utf-8"))

    def ef_of(s):
        return ef[s % N_SLOTS]

    def win_mean(s0, n):
        return sum(ef_of(s0 + i) for i in range(n)) / n

    rho_w = wsum = 0.0
    e_best = e_all = 0.0
    c_fifo_a = c_best_a = 0.0
    for j in A_JOBS:
        n = int(math.ceil(j["dur_h"] / SLOT_H))
        arr = j["arr"]
        fifo_mean = win_mean(arr, n)                       # FIFO 自然时段（不计容量）
        best = min(win_mean(s, n) for s in range(arr, arr + int(DEFER_A / SLOT_H) + 1))
        e = NODES_A * P_A * SLOT_H * PUE * n               # 该作业设施能耗 kWh
        rho_w += e * (1 - best / fifo_mean)
        wsum += e
        e_all += e
        e_best += e
        c_fifo_a += e * fifo_mean / 1000.0
        c_best_a += e * best / 1000.0
    rho = rho_w / wsum
    # 预算内理想天花板：全部 A 类都搬到预算窗口内最优时段（不限容量）
    ceiling_budget = (c_fifo_a - c_best_a) / res["carbon_fifo_kg"] * 100
    mean_ef = sum(ef) / len(ef)
    var = sum((x - mean_ef) ** 2 for x in ef) / len(ef)
    cv = (var ** 0.5) / mean_ef
    # 日内振幅：逐日 (max-min)/mean，取均值，用于对照
    daily = []
    for d in range(DAYS):
        seg = ef[d * 48:(d + 1) * 48]
        daily.append((max(seg) - min(seg)) / (sum(seg) / len(seg)))
    return {"month": ym, "mean_ef": round(mean_ef, 1), "cv": round(cv, 4),
            "diurnal_amp": round(sum(daily) / len(daily), 4),
            "rho": round(rho, 4),
            "ceiling_global": res["ceiling_pct"],
            "ceiling_budget": round(ceiling_budget, 2),
            "achieved": res["reduction_carbon_aware_pct"],
            "a_share": res["a_energy_share"],
            "delay": res["a_delay_mean_h"]}


rows = [analyse(m) for m in MONTHS]

hdr = ("月份", "均值", "CV", "日内振幅", "rho", "全月天花板", "预算天花板", "实际减排", "达成/预算")
print("%-9s %7s %7s %8s %7s %10s %10s %9s %9s" % hdr)
for r in rows:
    ratio = r["achieved"] / r["ceiling_budget"] * 100
    print("%-9s %7.1f %7.3f %8.3f %7.3f %9.2f%% %9.2f%% %8.2f%% %8.1f%%"
          % (r["month"], r["mean_ef"], r["cv"], r["diurnal_amp"], r["rho"],
             r["ceiling_global"], r["ceiling_budget"], r["achieved"], ratio))


def corr(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sx = (sum((x - mx) ** 2 for x in xs) / n) ** 0.5
    sy = (sum((y - my) ** 2 for y in ys) / n) ** 0.5
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / n
    return cov / (sx * sy)


ach = [r["achieved"] for r in rows]
print("\n与「实际减排」的相关系数：")
for k, lab in [("cv", "全月 CV（离散度）"),
               ("diurnal_amp", "日内振幅"),
               ("rho", "预算窗口可及对比度 rho"),
               ("mean_ef", "月均碳强度")]:
    print("  %-22s r = %+.3f" % (lab, corr([r[k] for r in rows], ach)))

print("\n与「预算天花板」的相关系数：")
for k, lab in [("cv", "全月 CV"), ("rho", "rho")]:
    print("  %-22s r = %+.3f"
          % (lab, corr([r[k] for r in rows], [r["ceiling_budget"] for r in rows])))

with io.open(os.path.join(BASE, "robustness_months.csv"), "w",
             encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
print("\n已写 robustness_months.csv")

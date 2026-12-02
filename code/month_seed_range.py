# -*- coding: utf-8 -*-
"""month_seed_range.py —— 对某个月份做 30 种子检验（逐月稳健性只有 seed 42）。

用途：V-C 报到 4.2% 的那个月离 5% 线最近，审稿人会问「换个种子会不会越线」。
本脚本对该月跑 seeds 42–71，给出减排率的均值/区间/标准差与延迟统计。

用法：python experiments/carbon_sim/month_seed_range.py 2025-06 [2025-05 ...]
输出：month_seed_range_<YYYY-MM>.json
"""
import csv
import io
import json
import math
import os
import random
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
SLOT_H, N_SLOTS, DAYS = 0.5, 1440, 30
P_IDLE, P_MAX, PUE = 0.40, 1.00, 1.40
U = {"A": 0.85, "B": 0.75, "C": 0.50}
P = {k: P_IDLE + U[k] * (P_MAX - P_IDLE) for k in U}
SEEDS = list(range(42, 72))
DEFER_A, DEFER_B = 24.0, 6.0


def load_ef(month):
    ef = [None] * N_SLOTS
    for row in csv.DictReader(io.open(os.path.join(BASE, "uk_ci_%s.csv" % month),
                                      encoding="utf-8")):
        f = row["from"]
        if f[:7] != month:
            continue
        d, h, m = int(f[8:10]), int(f[11:13]), int(f[14:16])
        idx = (d - 1) * 48 + h * 2 + (1 if m >= 30 else 0)
        if idx < N_SLOTS:
            ef[idx] = float(row["gco2_per_kwh"])
    assert all(v is not None for v in ef), "序列不足 30 天：%s" % month
    return ef


def build_jobs(seed):
    random.seed(seed)
    jobs = []
    for k in range(60):
        day = k // 3
        hour = random.choice([7.0, 13.0, 19.0]) + random.uniform(-1.0, 1.0)
        jobs.append({"id": "A%02d" % k, "cls": "A", "nodes": 8,
                     "dur_h": random.uniform(8.0, 16.0),
                     "arr_slot": int((day * 24 + hour) / SLOT_H),
                     "budget_slots": int(DEFER_A / SLOT_H)})
    for d in range(DAYS):
        for k in range(8):
            jobs.append({"id": "B%02d%d" % (d, k), "cls": "B", "nodes": 4, "dur_h": 2.0,
                         "arr_slot": int((d * 24 + 8.0 + k * (2.0 / 3.0)) / SLOT_H),
                         "budget_slots": int(DEFER_B / SLOT_H)})
    t = 0.0
    while t < DAYS * 24:
        t += random.expovariate(12.0 / 24.0)
        if t >= DAYS * 24:
            break
        jobs.append({"id": "C%.3f" % t, "cls": "C", "nodes": 1,
                     "dur_h": random.uniform(0.5, 2.0),
                     "arr_slot": int(t / SLOT_H), "budget_slots": 0})
    jobs.sort(key=lambda j: (j["arr_slot"], j["id"]))
    return jobs


def run(ef, jobs, policy):
    occ = [0] * N_SLOTS
    res = []

    def occ_at(s):
        return occ[s] if 0 <= s < N_SLOTS else 0

    def fits(s, dur, nodes):
        return all(occ_at(s2) + nodes <= 64 for s2 in range(s, s + dur))

    for j in jobs:
        dur = int(math.ceil(j["dur_h"] / SLOT_H))
        end_cap = j["arr_slot"] + j["budget_slots"]
        if policy == "fifo" or j["cls"] == "C":
            s = j["arr_slot"]
            while occ_at(s) + j["nodes"] > 64:
                s += 1
            start = s
        else:
            best_s, best_v = None, None
            for s in range(j["arr_slot"], end_cap + 1):
                if not fits(s, dur, j["nodes"]):
                    continue
                v = sum(ef[(s2) % N_SLOTS] for s2 in range(s, s + dur)) / dur
                if best_v is None or v < best_v:
                    best_s, best_v = s, v
            start = best_s if best_s is not None else j["arr_slot"]
        for s2 in range(start, min(start + dur, N_SLOTS)):
            occ[s2] += j["nodes"]
        res.append({"cls": j["cls"], "nodes": j["nodes"], "start": start, "dur": dur,
                    "arr": j["arr_slot"]})
    energy = carbon = 0.0
    for s in range(N_SLOTS):
        nodes = sum(r["nodes"] for r in res if r["start"] <= s < r["start"] + r["dur"])
        pw = sum(r["nodes"] * P[r["cls"]] for r in res
                 if r["start"] <= s < r["start"] + r["dur"])
        e = (pw + max(0, 64 - nodes) * P_IDLE) * PUE * SLOT_H
        energy += e
        carbon += e * ef[s] / 1000.0
    delays = [(r["start"] - r["arr"]) * SLOT_H for r in res if r["cls"] == "A"]
    return energy, carbon, sum(delays) / len(delays)


for month in sys.argv[1:]:
    ef = load_ef(month)
    reds, dly = [], []
    for sd in SEEDS:
        jobs = build_jobs(sd)
        _, f, _ = run(ef, jobs, "fifo")
        _, c, d = run(ef, jobs, "carbon_aware")
        reds.append((1 - c / f) * 100)
        dly.append(d)
    m = sum(reds) / len(reds)
    sd_ = (sum((x - m) ** 2 for x in reds) / len(reds)) ** 0.5
    out = {"month": month, "n_seeds": len(reds),
           "reduction_mean": round(m, 2), "reduction_min": round(min(reds), 2),
           "reduction_max": round(max(reds), 2), "reduction_sd": round(sd_, 2),
           "seeds_below_5pct": sum(1 for x in reds if x < 5.0),
           "seed42": round(reds[0], 2),
           "delay_mean": round(sum(dly) / len(dly), 2),
           "delay_max": round(max(dly), 2)}
    io.open(os.path.join(BASE, "month_seed_range_%s.json" % month), "w",
            encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
    print("%s  30 种子：均值 %.2f%%（%.2f–%.2f，sd %.2f），seed42 %.2f%%，低于 5%% 的种子 %d/%d，延迟均值 %.1f h"
          % (month, m, min(reds), max(reds), sd_, reds[0],
             out["seeds_below_5pct"], len(reds), out["delay_mean"]))

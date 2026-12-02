# -*- coding: utf-8 -*-
"""sleep_seeds.py —— 休眠反事实的 30 种子分布（与正文 V-E 的主结论同口径）。

为什么需要它：
  正文的主结论用 30 种子均值（3.4%），但休眠反事实（57.6% / 12.4% / 62.9%）
  原先只来自 seed 42 一次运行，两类数字口径不一致。本脚本对 seeds 42–71
  逐一重跑 FIFO 与碳感知调度，再套用与 IV-E 完全相同的休眠模型：
    * 节点连续空闲 >= 2 个时隙（即空闲满 30 min）才挂起，残余 0.05 kW；
    * 作业落到节点上付一次唤醒：2 min × 1.00 kW，按当月平均强度折算碳；
    * 不重排作业，只改未占用节点的功率。
  调度逻辑与 simulate_sweep.py 一致（容量判据用节点数），输出
  sleep_seeds.json 供正文与 verify_paper2.py 使用。

用法：python experiments/carbon_sim/sleep_seeds.py
"""
import copy
import csv
import io
import json
import math
import os
import random

BASE = os.path.dirname(os.path.abspath(__file__))
SLOT_H, N_SLOTS, DAYS = 0.5, 1440, 30
P_IDLE, P_MAX, PUE = 0.40, 1.00, 1.40
U = {"A": 0.85, "B": 0.75, "C": 0.50}
P = {k: P_IDLE + U[k] * (P_MAX - P_IDLE) for k in U}
DEFAULT = dict(n_nodes=64, n_a=60, n_b_day=8, lam_c=12.0,
               nodes_a=8, nodes_b=4, nodes_c=1,
               dur_a=(8.0, 16.0), dur_b=2.0, dur_c=(0.5, 2.0),
               defer_a=24.0, defer_b=6.0)
SEEDS = list(range(42, 72))
P_SLEEP, KEEP_SLOTS, WAKE_MIN = 0.05, 2, 2.0


def load_ef(month="2025-11"):
    ef = [None] * N_SLOTS
    for row in csv.DictReader(io.open(os.path.join(BASE, "uk_ci_%s.csv" % month),
                                      encoding="utf-8")):
        f = row["from"]
        if f[:7] != month:
            continue
        d, h, m = int(f[8:10]), int(f[11:13]), int(f[14:16])
        idx = (d - 1) * 48 + h * 2 + (1 if m >= 30 else 0)
        if idx < N_SLOTS:
            ef[idx] = float(row["co2_per_kwh"] if "co2_per_kwh" in row else row["gco2_per_kwh"])
    assert all(v is not None for v in ef)
    return ef


EF = load_ef()
EF_MEAN = sum(EF) / len(EF)


def build_jobs(P_, seed):
    random.seed(seed)
    jobs = []
    for k in range(P_["n_a"]):
        day = k // 3
        hour = random.choice([7.0, 13.0, 19.0]) + random.uniform(-1.0, 1.0)
        jobs.append({"id": "A%02d" % k, "cls": "A", "nodes": P_["nodes_a"],
                     "dur_h": random.uniform(*P_["dur_a"]),
                     "arr_slot": int((day * 24 + hour) / SLOT_H),
                     "budget_slots": int(P_["defer_a"] / SLOT_H)})
    for d in range(DAYS):
        for k in range(P_["n_b_day"]):
            jobs.append({"id": "B%02d%d" % (d, k), "cls": "B", "nodes": P_["nodes_b"],
                         "dur_h": P_["dur_b"],
                         "arr_slot": int((d * 24 + 8.0 + k * (2.0 / 3.0)) / SLOT_H),
                         "budget_slots": int(P_["defer_b"] / SLOT_H)})
    t = 0.0
    while t < DAYS * 24:
        t += random.expovariate(P_["lam_c"] / 24.0)
        if t >= DAYS * 24:
            break
        jobs.append({"id": "C%.3f" % t, "cls": "C", "nodes": P_["nodes_c"],
                     "dur_h": random.uniform(*P_["dur_c"]),
                     "arr_slot": int(t / SLOT_H), "budget_slots": 0})
    jobs.sort(key=lambda j: (j["arr_slot"], j["id"]))
    return jobs


def schedule(P_, seed, policy):
    N = P_["n_nodes"]
    jobs = build_jobs(P_, seed)
    occ = [0] * N_SLOTS
    out = []

    def occ_at(s):
        return occ[s] if 0 <= s < N_SLOTS else 0

    def fits(s, dur, nodes):
        return all(occ_at(s2) + nodes <= N for s2 in range(s, s + dur))

    for j in jobs:
        dur = int(math.ceil(j["dur_h"] / SLOT_H))
        end_cap = j["arr_slot"] + j["budget_slots"]
        if policy == "fifo" or j["cls"] == "C":
            s = j["arr_slot"]
            while occ_at(s) + j["nodes"] > N:
                s += 1
            start = s
        else:
            best_s, best_v = None, None
            for s in range(j["arr_slot"], end_cap + 1):
                if not fits(s, dur, j["nodes"]):
                    continue
                v = sum(EF[(s2) % N_SLOTS] for s2 in range(s, s + dur)) / dur
                if best_v is None or v < best_v:
                    best_s, best_v = s, v
            start = best_s if best_s is not None else j["arr_slot"]
        for s2 in range(start, min(start + dur, N_SLOTS)):
            occ[s2] += j["nodes"]
        out.append({"cls": j["cls"], "nodes": j["nodes"], "start": start, "dur": dur})
    return out


def evaluate(res, sleep):
    """返回 (电 kWh, 碳 kg)；sleep=True 时套用挂起模型。"""
    idle = [0] * N_SLOTS
    for r in res:
        for s in range(r["start"], min(r["start"] + r["dur"], N_SLOTS)):
            idle[s] += r["nodes"]
    idle = [64 - b for b in idle]
    if sleep:
        slp = [0] * N_SLOTS
        for s in range(N_SLOTS):
            if s + 1 < KEEP_SLOTS:
                continue
            slp[s] = min(idle[s - k] for k in range(KEEP_SLOTS))
    else:
        slp = [0] * N_SLOTS
    power = [0.0] * N_SLOTS
    for r in res:
        for s in range(r["start"], min(r["start"] + r["dur"], N_SLOTS)):
            power[s] += r["nodes"] * P[r["cls"]]
    energy = carbon = 0.0
    for s in range(N_SLOTS):
        it = power[s] + (idle[s] - slp[s]) * P_IDLE + slp[s] * P_SLEEP
        e = it * PUE * SLOT_H
        energy += e
        carbon += e * EF[s] / 1000.0
    if sleep:
        wake = len(res) * (WAKE_MIN / 60.0) * 1.00 * PUE
        energy += wake
        carbon += wake * EF_MEAN / 1000.0
    return energy, carbon


rows = []
for sd in SEEDS:
    P_ = copy.deepcopy(DEFAULT)
    fifo, ca = schedule(P_, sd, "fifo"), schedule(P_, sd, "carbon_aware")
    e0, f0 = evaluate(fifo, False)
    e1, f1 = evaluate(fifo, True)
    e2, c1 = evaluate(ca, True)
    rows.append({"seed": sd,
                 "sleep_only_pct": round((f0 - f1) / f0 * 100, 2),
                 "sleep_energy_pct": round((e0 - e1) / e0 * 100, 2),
                 "shift_under_sleep_pct": round((f1 - c1) / f1 * 100, 2),
                 "combined_pct": round((f0 - c1) / f0 * 100, 2),
                 "fifo_sleep_kwh": round(e1, 1), "ca_sleep_kwh": round(e2, 1)})


def agg(k):
    v = [r[k] for r in rows]
    m = sum(v) / len(v)
    sd_ = (sum((x - m) ** 2 for x in v) / len(v)) ** 0.5
    return {"mean": round(m, 2), "min": round(min(v), 2), "max": round(max(v), 2),
            "sd": round(sd_, 2), "seed42": v[0]}


out = {"n_seeds": len(rows),
       "sleep_only_pct": agg("sleep_only_pct"),
       "sleep_energy_pct": agg("sleep_energy_pct"),
       "shift_under_sleep_pct": agg("shift_under_sleep_pct"),
       "combined_pct": agg("combined_pct"),
       "fifo_sleep_kwh": agg("fifo_sleep_kwh"),
       "ca_sleep_kwh": agg("ca_sleep_kwh"),
       "rows": rows}
io.open(os.path.join(BASE, "sleep_seeds.json"), "w", encoding="utf-8").write(
    json.dumps(out, ensure_ascii=False, indent=2))

for k in ("sleep_only_pct", "sleep_energy_pct", "shift_under_sleep_pct", "combined_pct"):
    a = out[k]
    print("%-22s 均值 %5.2f%%  区间 %.2f–%.2f  sd %.2f  (seed42 %.2f)"
          % (k, a["mean"], a["min"], a["max"], a["sd"], a["seed42"]))
print("休眠后两个日程能耗均值：FIFO %.0f kWh，碳感知 %.0f kWh"
      % (out["fifo_sleep_kwh"]["mean"], out["ca_sleep_kwh"]["mean"]))

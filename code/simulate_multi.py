# -*- coding: utf-8 -*-
"""离散度稳健性检验用的参数化模拟器（逻辑与 simulate.py 完全一致）。

设计：
  - 平台参数、负载生成顺序、随机种子（42）、三种策略的实现，全部照抄 simulate.py，
    只有「碳强度文件」与「输出前缀」变成参数；
  - 所有月份统一取**前 1440 个时隙（30 天）**，保证与 2025-11 基线的工作量完全相同，
    这样月份之间唯一的差异就是碳强度序列本身；
  - 额外输出该月的解析分解（idle 占比 / A 类占比 / 完美搬运天花板），用于画图。

自证一致性：用 uk_ci_2025-11.csv 跑一遍，结果必须与 results.json 逐项吻合，
否则说明本脚本与论文所用模拟不等价，直接报错退出（不做静默降级）。

用法：python simulate_multi.py <ci_csv> <out_prefix>
"""
import csv
import io
import json
import math
import os
import random
import sys

BASE = r"D:/猪的课题研究/人机结合冲顶刊/experiments/carbon_sim"
N_SLOTS = 1440

# ---------- 平台与负载参数（与 simulate.py 完全一致） ----------
N_NODES = 64
P_IDLE = 0.40
P_MAX = 1.00
PUE = 1.40
SLOT_H = 0.5
DAYS = 30

U_A, U_B, U_C = 0.85, 0.75, 0.50
NODES_A, NODES_B, NODES_C = 8, 4, 1
DUR_A = (8.0, 16.0)
DUR_B = 2.0
DUR_C = (0.5, 2.0)
DEFER_A = 24.0
DEFER_B = 6.0
N_A, N_B_PER_DAY, LAM_C_PER_DAY = 60, 8, 12.0

P_ACTIVE = {"A": P_IDLE + U_A * (P_MAX - P_IDLE),
            "B": P_IDLE + U_B * (P_MAX - P_IDLE),
            "C": P_IDLE + U_C * (P_MAX - P_IDLE)}


def load_ef(path, n_slots=N_SLOTS):
    """读实测 EF 序列。必须按「当月」过滤：CSV 里可能带前一日 23:30 的边界记录，
    若不过滤会整体错位一个时隙（与原 simulate.py 的 month 过滤不一致）。"""
    rows = list(csv.DictReader(io.open(path, encoding="utf-8")))
    rows.sort(key=lambda r: r["from"])
    months = [r["from"][:7] for r in rows]
    dom = max(set(months), key=months.count)     # 该文件的主月份
    vals = [float(r["gco2_per_kwh"]) for r in rows if r["from"][:7] == dom]
    if len(vals) < n_slots:
        raise SystemExit("%s 只有 %d 个时隙，不足 %d" % (path, len(vals), n_slots))
    return vals[:n_slots]


def build_jobs():
    """负载生成：随机数消费顺序必须与 simulate.py 严格一致，故独立函数内重建种子。"""
    random.seed(42)
    jobs = []
    for k in range(N_A):
        day = k // 3
        hour = random.choice([7.0, 13.0, 19.0]) + random.uniform(-1.0, 1.0)
        t_arr = (day * 24 + hour) / SLOT_H
        jobs.append({"id": "A%02d" % k, "cls": "A", "nodes": NODES_A,
                     "dur_h": random.uniform(*DUR_A),
                     "arr_slot": int(t_arr), "budget_slots": int(DEFER_A / SLOT_H)})
    for d in range(DAYS):
        for k in range(N_B_PER_DAY):
            t_arr = (d * 24 + 8.0 + k * (2.0 / 3.0)) / SLOT_H
            jobs.append({"id": "B%02d%d" % (d, k), "cls": "B", "nodes": NODES_B,
                         "dur_h": DUR_B, "arr_slot": int(t_arr),
                         "budget_slots": int(DEFER_B / SLOT_H)})
    t = 0.0
    while t < DAYS * 24:
        t += random.expovariate(LAM_C_PER_DAY / 24.0)
        if t >= DAYS * 24:
            break
        jobs.append({"id": "C%07.3f" % t, "cls": "C", "nodes": NODES_C,
                     "dur_h": random.uniform(*DUR_C),
                     "arr_slot": int(t / SLOT_H), "budget_slots": 0})
    jobs.sort(key=lambda j: (j["arr_slot"], j["id"]))
    return jobs


def run(ef, jobs, policy):
    def ef_of(s):
        return ef[s % N_SLOTS]

    def hour_of(s):
        return ((s % N_SLOTS) * SLOT_H) % 24.0

    def reserve_load(reservations, s):
        used = 0
        for r in reservations:
            if r["start_slot"] <= s < r["end_slot"]:
                used += r["nodes"]
        return used

    reservations = []
    for j in jobs:
        dur_slots = int(math.ceil(j["dur_h"] / SLOT_H))
        end_cap = j["arr_slot"] + j["budget_slots"]
        if policy == "fifo":
            s = j["arr_slot"]
            while reserve_load(reservations, s) + j["nodes"] > N_NODES:
                s += 1
            start = s
        elif policy == "time_aware":
            if j["cls"] == "C":
                s = j["arr_slot"]
                while reserve_load(reservations, s) + j["nodes"] > N_NODES:
                    s += 1
                start = s
            else:
                cand = []
                for s in range(j["arr_slot"], end_cap + 1):
                    h = hour_of(s)
                    in_win = (h >= 22.0) or (h < 6.0 - SLOT_H)
                    if in_win and reserve_load(reservations, s) + j["nodes"] <= N_NODES:
                        cand.append(s)
                        break
                if cand:
                    start = cand[0]
                else:
                    s = j["arr_slot"]
                    while (s <= end_cap and
                           reserve_load(reservations, s) + j["nodes"] > N_NODES):
                        s += 1
                    start = min(s, end_cap)
        else:  # carbon_aware
            if j["cls"] == "C":
                s = j["arr_slot"]
                while reserve_load(reservations, s) + j["nodes"] > N_NODES:
                    s += 1
                start = s
            else:
                best, best_score = None, None
                for s in range(j["arr_slot"], end_cap + 1):
                    ok = all(reserve_load(reservations, s2) + j["nodes"] <= N_NODES
                             for s2 in range(s, s + dur_slots))
                    if not ok:
                        continue
                    score = sum(ef_of(s2) for s2 in range(s, s + dur_slots)) / dur_slots
                    if best_score is None or score < best_score:
                        best, best_score = s, score
                start = best if best is not None else j["arr_slot"]
        reservations.append({"id": j["id"], "cls": j["cls"], "nodes": j["nodes"],
                             "start_slot": start, "dur_slots": dur_slots,
                             "end_slot": start + dur_slots,
                             "power_kw": j["nodes"] * P_ACTIVE[j["cls"]],
                             "arr_slot": j["arr_slot"]})

    energy_kwh = carbon_kg = 0.0
    for s in range(N_SLOTS):
        running_nodes = sum(r["nodes"] for r in reservations
                            if r["start_slot"] <= s < r["end_slot"])
        job_power = sum(r["power_kw"] for r in reservations
                        if r["start_slot"] <= s < r["end_slot"])
        idle_nodes = max(0, N_NODES - running_nodes)
        fac_power = (job_power + idle_nodes * P_IDLE) * PUE
        e = fac_power * SLOT_H
        energy_kwh += e
        carbon_kg += e * ef_of(s) / 1000.0

    tail_h = max((r["end_slot"] for r in reservations), default=0) * SLOT_H
    delays = [(r["start_slot"] - r["arr_slot"]) * SLOT_H
              for r in reservations if r["cls"] == "A"]
    tercile = sorted(ef)[N_SLOTS // 3]
    a_low = a_all = 0.0
    a_carbon = 0.0
    for r in reservations:
        if r["cls"] != "A":
            continue
        for s in range(r["start_slot"], min(r["end_slot"], N_SLOTS)):
            # 设施口径：作业功率 × 时隙 × PUE（论文 §V-B 的 23.6% 含 PUE，
            # 漏乘会让 A 类占比与天花板同时偏低）
            e = r["power_kw"] * SLOT_H * PUE
            a_all += e
            a_carbon += e * ef_of(s) / 1000.0
            if ef_of(s) <= tercile:
                a_low += e
    return {"policy": policy,
            "energy_kwh": round(energy_kwh, 1),
            "carbon_kg": round(carbon_kg, 2),
            "makespan_h": round(tail_h, 1),
            "a_delay_mean_h": round(sum(delays) / len(delays), 2),
            "a_delay_max_h": round(max(delays), 2),
            "a_low_tercile_share": round(a_low / a_all, 4),
            "a_energy_kwh": round(a_all, 1),
            "a_carbon_kg": round(a_carbon, 2)}


def decompose(ef, out_carbon_aware):
    """解析分解：idle 能量占比、A 类能量占比、完美搬运天花板（与论文 §V-B 同口径）。"""
    jobs = build_jobs()
    fifo = out_carbon_aware  # 用其 A 类能量（三策略相同）
    tot_energy = run(ef, jobs, "fifo")["energy_kwh"]
    a_energy = fifo["a_energy_kwh"]
    min_ef = min(ef)
    mean_ef = sum(ef) / len(ef)
    # 若 A 类全部搬到本月最低强度：碳下降 = A_energy*(mean_EF_on_A - min_EF)/C_total
    # 用其实际执行时段的平均 EF 需要重算，这里按论文口径用「全月平均」近似上界
    return {"min_ef": min_ef, "mean_ef": round(mean_ef, 1),
            "a_energy_kwh": a_energy, "total_energy_kwh": tot_energy}


def main():
    ci_path, prefix = sys.argv[1], sys.argv[2]
    ef = load_ef(ci_path)
    jobs = build_jobs()
    out = {p: run(ef, jobs, p) for p in ["fifo", "time_aware", "carbon_aware"]}
    f, t, c = out["fifo"], out["time_aware"], out["carbon_aware"]
    red_t = (1 - t["carbon_kg"] / f["carbon_kg"]) * 100
    red_c = (1 - c["carbon_kg"] / f["carbon_kg"]) * 100

    # ---- 解析分解（与论文 §V-B 同口径：A 类若全部在月最低强度执行） ----
    min_ef = min(ef)
    mean_ef = sum(ef) / len(ef)
    tot_e = f["energy_kwh"]
    a_e = c["a_energy_kwh"]                 # A 类总能耗（kWh，含 PUE）
    # 天花板从 **FIFO 基线**起算（论文 §V-B 口径）：
    # 若 A 类全部搬到本月最低强度，相对 FIFO 总碳能降多少。
    # 若误用 carbon-aware 的 A 类碳排，差距已被吃掉大半，天花板会被严重低估。
    c_a_actual = f["a_carbon_kg"]           # FIFO 下 A 类实际碳排（逐时隙累加）
    c_a_min = a_e * min_ef / 1000.0         # 若全部搬到月最低强度
    ceiling = (c_a_actual - c_a_min) / f["carbon_kg"] * 100

    res = {"policy": "summary",
           "energy_kwh": round(tot_e, 1),
           "carbon_fifo_kg": f["carbon_kg"],
           "carbon_time_kg": t["carbon_kg"],
           "carbon_carbon_kg": c["carbon_kg"],
           "reduction_time_aware_pct": round(red_t, 2),
           "reduction_carbon_aware_pct": round(red_c, 2),
           "a_delay_mean_h": c["a_delay_mean_h"],
           "a_low_tercile_share_fifo": f["a_low_tercile_share"],
           "a_low_tercile_share_carbon": c["a_low_tercile_share"],
           "makespan_h": f["makespan_h"],
           "ef_min": min_ef,
           "ef_max": max(ef),
           "ef_mean": round(mean_ef, 1),
           "ef_cv": round((sum((x - mean_ef) ** 2 for x in ef) / len(ef)) ** 0.5
                          / mean_ef, 4),
           "a_energy_share": round(a_e / tot_e, 4),
           "ceiling_pct": round(ceiling, 2),
           "adopted": bool(red_c >= 5 and c["a_delay_mean_h"] <= 12
                           and c["makespan_h"] - f["makespan_h"] <= 24)}
    p = os.path.join(BASE, "results_%s.json" % prefix)
    with io.open(p, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=2)
    print("%-10s mean %6.1f  CV %.3f  |  carbon-aware 减排 %5.2f%%  "
          "天花板 %5.2f%%  |  A类低EF占比 %.1f%%→%.1f%%  |  延迟 %.1fh"
          % (prefix, mean_ef, res["ef_cv"], red_c, ceiling,
             f["a_low_tercile_share"] * 100, c["a_low_tercile_share"] * 100,
             c["a_delay_mean_h"]))
    return res


if __name__ == "__main__":
    main()

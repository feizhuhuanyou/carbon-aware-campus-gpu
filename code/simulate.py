# -*- coding: utf-8 -*-
"""
碳感知调度离散事件模拟（simulation study）
数据：UK National Grid ESO 实测半小时碳强度 2025-11（1441 时段，actual）
集群：64 GPU 节点，P_idle=0.40kW，P_max=1.00kW，PUE=1.40（固定假设）
负载：A 预训练（可延 24h）/ B 周期优化（可延 6h）/ C 推理（不可延）
策略：FIFO 基线 vs Time-aware（22-06 时段偏好）vs Carbon-aware（预算内选最低 EF 窗口）

预注册决策规则（跑数前固定）：
  采纳 carbon-aware 当且仅当 相对 FIFO 总碳排降幅 >= 5%
  且 A 类作业平均起始延迟 <= 12h 且 makespan 增幅 <= 24h。
seed=42，单月单次复现（论文中如实声明）。
"""
import csv
import io
import json
import math
import random
from collections import deque

random.seed(42)

# ---------- 参数 ----------
N_NODES = 64
P_IDLE = 0.40      # kW
P_MAX = 1.00       # kW
PUE = 1.40
SLOT_H = 0.5       # 每时段半小时
N_SLOTS = 1440     # 720h
DAYS = 30

U_A, U_B, U_C = 0.85, 0.75, 0.50
NODES_A, NODES_B, NODES_C = 8, 4, 1
DUR_A = (8.0, 16.0)     # h
DUR_B = 2.0
DUR_C = (0.5, 2.0)
DEFER_A = 24.0          # h 可延迟预算
DEFER_B = 6.0
N_A, N_B_PER_DAY, LAM_C_PER_DAY = 60, 8, 12.0

P_ACTIVE = {"A": P_IDLE + U_A * (P_MAX - P_IDLE),
            "B": P_IDLE + U_B * (P_MAX - P_IDLE),
            "C": P_IDLE + U_C * (P_MAX - P_IDLE)}

# ---------- 碳强度数据 ----------
ci = {}
with io.open(r"D:/猪的课题研究/人机结合冲顶刊/experiments/carbon_sim/uk_ci_2025-11.csv",
             encoding="utf-8") as fh:
    for row in csv.DictReader(fh):
        f = row["from"]                       # e.g. 2025-11-01T00:00Z
        month = int(f[5:7])
        if month != 11:                       # 丢弃跨界的 10-31T23:30 记录
            continue
        day = int(f[8:10]); hh = int(f[11:13]); mm = int(f[14:16])
        idx = (day - 1) * 48 + hh * 2 + (1 if mm >= 30 else 0)
        ci[idx] = float(row["gco2_per_kwh"])

EF = [ci[i] for i in range(N_SLOTS)]          # gCO2/kWh
assert len(EF) == N_SLOTS and all(e > 0 for e in EF)
TERCILE = sorted(EF)[N_SLOTS // 3]            # 低 EF 三分位阈值

def ef_of(slot): return EF[slot % N_SLOTS]

def hour_of(slot): return ((slot % N_SLOTS) * SLOT_H) % 24.0

# ---------- 负载生成 ----------
jobs = []
jid = 0
# A：60 个，前 20 天均匀铺开（每天 3 个，时刻加抖动）
for k in range(N_A):
    day = k // 3
    hour = random.choice([7.0, 13.0, 19.0]) + random.uniform(-1.0, 1.0)
    t_arr = (day * 24 + hour) / SLOT_H
    jobs.append({"id": f"A{k:02d}", "cls": "A", "nodes": NODES_A,
                 "dur_h": random.uniform(*DUR_A),
                 "arr_slot": int(t_arr), "budget_slots": int(DEFER_A / SLOT_H)})
# B：每天 8 个，固定时刻 08:00 起，间隔 40min
for d in range(DAYS):
    for k in range(N_B_PER_DAY):
        t_arr = (d * 24 + 8.0 + k * (2.0 / 3.0)) / SLOT_H
        jobs.append({"id": f"B{d:02d}{k}", "cls": "B", "nodes": NODES_B,
                     "dur_h": DUR_B,
                     "arr_slot": int(t_arr), "budget_slots": int(DEFER_B / SLOT_H)})
# C：泊松到达（一天 12 个均值），先到先得立即执行
t = 0.0
while t < DAYS * 24:
    t += random.expovariate(LAM_C_PER_DAY / 24.0)
    if t >= DAYS * 24:
        break
    jobs.append({"id": f"C{t:07.3f}", "cls": "C", "nodes": NODES_C,
                 "dur_h": random.uniform(*DUR_C),
                 "arr_slot": int(t / SLOT_H), "budget_slots": 0})

jobs.sort(key=lambda j: (j["arr_slot"], j["id"]))
print("作业数：A", sum(1 for j in jobs if j['cls'] == 'A'),
      "B", sum(1 for j in jobs if j['cls'] == 'B'),
      "C", sum(1 for j in jobs if j['cls'] == 'C'))

# ---------- 调度 ----------
def reserve_load(reservations, s, exclude=None):
    """时段 s 上已承诺的节点占用（不含 exclude 作业）。"""
    used = 0
    for r in reservations:
        if r is exclude:
            continue
        if r["start_slot"] <= s < r["end_slot"]:
            used += r["nodes"]
    return used

def schedule(policy):
    reservations = []   # {id, cls, nodes, start_slot, end_slot, dur_h}
    for j in jobs:
        dur_slots = int(math.ceil(j["dur_h"] / SLOT_H))
        end_cap = j["arr_slot"] + j["budget_slots"]      # 最晚允许起始
        if policy == "fifo":
            # 从到达时起 FCFS：考虑已承诺负载，找第一个容量可行的时刻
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
                # 偏好 22:00-06:00 窗口：预算内找第一个进入窗口且容量可行的时刻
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
                    s = j["arr_slot"]                  # 窗口不可行则 ASAP
                    while (s <= end_cap and
                           reserve_load(reservations, s) + j["nodes"] > N_NODES):
                        s += 1
                    start = min(s, end_cap)
        elif policy == "carbon_aware":
            if j["cls"] == "C":
                s = j["arr_slot"]
                while reserve_load(reservations, s) + j["nodes"] > N_NODES:
                    s += 1
                start = s
            else:
                # 预算内取「作业时长上平均 EF」最低且全程容量可行的起点（贪心）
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
    # 逐时段聚合
    slot_power, slot_jobs = [0.0] * N_SLOTS, []
    for r in reservations:
        for s in range(r["start_slot"], min(r["end_slot"], N_SLOTS)):
            slot_power[s] += r["power_kw"]
    rows = []
    energy_kwh = carbon_kg = 0.0
    for s in range(N_SLOTS):
        used = min(slot_power[s] / P_MAX * 0 + 0, 0)  # placeholder no-op
        it_idle = max(0, N_NODES) * P_IDLE            # 全部节点 idle 基线
        # 正确口径：idle 节点 = N - 正在运行节点数；由各作业功率已含其自身节点的
        # P_idle+uΔP，故设施功率 = Σ作业功率 + (N - 运行节点数)*P_IDLE，再乘 PUE
        running_nodes = sum(r["nodes"] for r in reservations
                            if r["start_slot"] <= s < r["end_slot"])
        idle_nodes = max(0, N_NODES - running_nodes)
        it_power = slot_power[s] + idle_nodes * P_IDLE
        fac_power = it_power * PUE
        e = fac_power * SLOT_H
        c = e * ef_of(s) / 1000.0
        energy_kwh += e
        carbon_kg += c
        rows.append((s, round(it_power, 3), round(fac_power, 3),
                     round(e, 4), round(c, 5)))
    # 溢出作业（超过 720h 的尾巴）
    tail_h = max((r["end_slot"] for r in reservations), default=0) * SLOT_H
    makespan_h = tail_h
    # A 类延迟统计
    delays = [(r["start_slot"] - r["arr_slot"]) * SLOT_H
              for r in reservations if r["cls"] == "A"]
    # A 类能耗的 EF 三分位占比
    a_low = a_all = 0.0
    for r in reservations:
        if r["cls"] != "A":
            continue
        for s in range(r["start_slot"], min(r["end_slot"], N_SLOTS)):
            e = r["power_kw"] * SLOT_H
            a_all += e
            if ef_of(s) <= TERCILE:
                a_low += e
    return {"policy": policy, "energy_kwh": round(energy_kwh, 1),
            "carbon_kg": round(carbon_kg, 2), "makespan_h": round(makespan_h, 1),
            "a_delay_mean_h": round(sum(delays) / len(delays), 2),
            "a_delay_max_h": round(max(delays), 2),
            "a_low_tercile_share": round(a_low / a_all, 4),
            "slot_rows": rows, "reservations": reservations}

out = {}
for pol in ["fifo", "time_aware", "carbon_aware"]:
    res = schedule(pol)
    out[pol] = res
    print(f"{pol:13s} energy={res['energy_kwh']:>9} kWh  carbon={res['carbon_kg']:>8} kg"
          f"  makespan={res['makespan_h']:>6} h  A延迟均值={res['a_delay_mean_h']}h"
          f"  A低EF占比={res['a_low_tercile_share']*100:.1f}%")

f, t, c = out["fifo"], out["time_aware"], out["carbon_aware"]
red_t = (1 - t["carbon_kg"] / f["carbon_kg"]) * 100
red_c = (1 - c["carbon_kg"] / f["carbon_kg"]) * 100
print(f"time_aware  减排 {red_t:.1f}%")
print(f"carbon_aware 减排 {red_c:.1f}%  | 决策规则判定:",
      "采纳" if (red_c >= 5 and c["a_delay_mean_h"] <= 12 and
                 c["makespan_h"] - f["makespan_h"] <= 24) else "不采纳")

# ---------- 落盘 ----------
base = r"D:/猪的课题研究/人机结合冲顶刊/experiments/carbon_sim"
summary = {p: {k: v for k, v in out[p].items()
               if k not in ("slot_rows", "reservations")}
           for p in out}
summary["_derived"] = {"reduction_time_aware_pct": round(red_t, 2),
                       "reduction_carbon_aware_pct": round(red_c, 2),
                       "tercile_threshold_gco2": TERCILE}
with io.open(base + "/results.json", "w", encoding="utf-8") as fh:
    json.dump(summary, fh, ensure_ascii=False, indent=2)
for p in out:
    with io.open(f"{base}/slots_{p}.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["slot", "it_power_kw", "fac_power_kw", "energy_kwh", "carbon_kg"])
        w.writerows(out[p]["slot_rows"])
    with io.open(f"{base}/jobs_{p}.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "cls", "nodes", "arr_slot", "start_slot", "dur_slots"])
        for r in out[p]["reservations"]:
            w.writerow([r["id"], r["cls"], r["nodes"], r["arr_slot"],
                        r["start_slot"], r["dur_slots"]])
print("已写 results.json 与 6 个 CSV")

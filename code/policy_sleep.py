# -*- coding: utf-8 -*-
"""policy_sleep.py —— 空闲挂起（policy D）反事实及其敏感性。

模型（与正文 IV-E 一致）：
  * 节点连续空闲 >= L 个半小时时段后进入挂起，残余 p_sleep kW；
  * 作业落到已挂起节点时付一次唤醒：wake_min 分钟满功率（1.00 kW）能耗，
    按当月平均强度折算碳；唤醒能耗之外的延迟不计入（见正文说明）；
  * 作业功率、时长、起止时段沿用 jobs_*.csv，调度结果不变。

基准参数：p_sleep = 0.05 kW、L = 1 个时段（30 min）、wake = 2 min。
敏感性：三维各做一次单因素扫描（见 sleep_sensitivity.csv）。

输出 sleep_policy.json / sleep_sensitivity.csv。
用法：python experiments/carbon_sim/policy_sleep.py
"""
import csv
import io
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
N_SLOTS, SLOT_H, PUE = 1440, 0.5, 1.40

P = {"A": 0.91, "B": 0.85, "C": 0.70}   # 0.40 + u·0.60

EF = [None] * N_SLOTS
for row in csv.DictReader(io.open(os.path.join(BASE, "uk_ci_2025-11.csv"), encoding="utf-8")):
    f = row["from"]
    if f[:7] != "2025-11":
        continue
    d, h, m = int(f[8:10]), int(f[11:13]), int(f[14:16])
    idx = (d - 1) * 48 + h * 2 + (1 if m >= 30 else 0)
    if idx < N_SLOTS:
        EF[idx] = float(row["gco2_per_kwh"])

EF_MEAN = sum(EF) / len(EF)


def load(pol):
    return [{"cls": r["cls"], "nodes": int(r["nodes"]), "start": int(r["start_slot"]),
             "dur": int(r["dur_slots"])}
            for r in csv.DictReader(io.open(os.path.join(BASE, "jobs_%s.csv" % pol),
                                            encoding="utf-8"))]


def idle_profile(jobs):
    busy = [0] * N_SLOTS
    for j in jobs:
        for s in range(j["start"], min(j["start"] + j["dur"], N_SLOTS)):
            busy[s] += j["nodes"]
    return [64 - b for b in busy]


def sleepable(idle, keep_slots):
    """连续空闲 >= keep_slots 的节点数：窗口内取最小值。"""
    out = [0] * N_SLOTS
    for s in range(N_SLOTS):
        if s + 1 < keep_slots:
            continue
        out[s] = min(idle[s - k] for k in range(keep_slots))
    return out


def evaluate(pol, sleep, p_sleep=0.05, keep_slots=1, wake_min=2.0):
    jobs = load(pol)
    idle = idle_profile(jobs)
    slp = sleepable(idle, keep_slots) if sleep else [0] * N_SLOTS
    power = [0.0] * N_SLOTS
    for j in jobs:
        p = j["nodes"] * P[j["cls"]]
        for s in range(j["start"], min(j["start"] + j["dur"], N_SLOTS)):
            power[s] += p
    energy = carbon = 0.0
    for s in range(N_SLOTS):
        it = power[s] + (idle[s] - slp[s]) * 0.40 + slp[s] * p_sleep
        e = it * PUE * SLOT_H
        energy += e
        carbon += e * EF[s] / 1000.0
    if sleep:
        wake = len(jobs) * (wake_min / 60.0) * 1.00 * PUE
        energy += wake
        carbon += wake * EF_MEAN / 1000.0
    return energy, carbon


def pair_sleep(**kw):
    f0 = evaluate("fifo", False)[1]
    f1 = evaluate("fifo", True, **kw)[1]
    c1 = evaluate("carbon_aware", True, **kw)[1]
    return {"sleep_pct": round((f0 - f1) / f0 * 100, 1),
            "shift_under_sleep_pct": round((f1 - c1) / f1 * 100, 2),
            "combined_pct": round((f0 - c1) / f0 * 100, 1),
            "sleep_kg": round(f1, 1), "combined_kg": round(c1, 1)}


base = pair_sleep()
print("基准（0.05 kW / 30 min / 2 min）：", base)

rows = []
for p in (0.05, 0.10, 0.15):
    rows.append(dict(dim="sleep power (kW)", value="%.2f" % p,
                     **pair_sleep(p_sleep=p)))
for keep in (1, 2, 6, 12):
    rows.append(dict(dim="idle timeout", value="%g h" % (keep * SLOT_H),
                     **pair_sleep(keep_slots=keep)))
for w in (2.0, 5.0, 10.0):
    rows.append(dict(dim="wake cost", value="%g min" % w,
                     **pair_sleep(wake_min=w)))

with io.open(os.path.join(BASE, "sleep_sensitivity.csv"), "w",
             encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=["dim", "value", "sleep_pct",
                                       "shift_under_sleep_pct", "combined_pct",
                                       "sleep_kg", "combined_kg"])
    w.writeheader()
    w.writerows(rows)

f0 = evaluate("fifo", False)[1]
c0 = evaluate("carbon_aware", False)[1]
res = {
    "baseline_kg": round(f0, 1),
    "fifo_sleep_kg": base["sleep_kg"],
    "carbon_aware_kg": round(c0, 1),
    "carbon_aware_sleep_kg": base["combined_kg"],
    "sleep_only_pct": base["sleep_pct"],
    "shift_only_pct": round((f0 - c0) / f0 * 100, 2),
    "shift_under_sleep_pct": base["shift_under_sleep_pct"],
    "shift_under_sleep_vs_base_pct": round((base["sleep_kg"] - base["combined_kg"]) / f0 * 100, 2),
    "combined_pct": base["combined_pct"],
    "combined_kg_saved": round(f0 - base["combined_kg"], 1),
    "sleep_energy_pct": round((evaluate("fifo", False)[0] - evaluate("fifo", True)[0])
                              / evaluate("fifo", False)[0] * 100, 1),
}
io.open(os.path.join(BASE, "sleep_policy.json"), "w", encoding="utf-8").write(
    json.dumps(res, ensure_ascii=False, indent=2))

print("\n%-18s %-8s %8s %10s %9s" % ("维度", "取值", "仅挂起", "挂起后平移", "合计"))
for r in rows:
    print("%-18s %-8s %7.1f%% %9.2f%% %8.1f%%" % (r["dim"], r["value"], r["sleep_pct"],
                                                  r["shift_under_sleep_pct"],
                                                  r["combined_pct"]))
print("\n", json.dumps(res, ensure_ascii=False))

# -*- coding: utf-8 -*-
"""simulate_sweep.py —— 论文二敏感性分析。

把 simulate.py 的逻辑参数化（同一套随机数消费顺序，seed 42 必须复现
3.27% / 3,971.6 kg），然后在四个维度上扫描：
    占用率   （同一机队，负载放大/缩小）
    idle/max 比（P_idle 0.2→0.5 kW）
    可延迟负载占比（A 类作业数）
    延迟预算（6 h→7 d）

输出 sensitivity.csv / sensitivity.json，供正文 Table IV 与 verify_paper2.py 使用。
用法：python experiments/carbon_sim/simulate_sweep.py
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

DEFAULT = dict(n_nodes=64, p_idle=0.40, p_max=1.00, pue=1.40,
               n_a=60, n_b_day=8, lam_c=12.0,
               nodes_a=8, nodes_b=4, nodes_c=1,
               u_a=0.85, u_b=0.75, u_c=0.50,
               dur_a=(8.0, 16.0), dur_b=2.0, dur_c=(0.5, 2.0),
               defer_a=24.0, defer_b=6.0, seed=42)


def load_ef(month="2025-11"):
    ef = [None] * N_SLOTS
    path = os.path.join(BASE, "uk_ci_%s.csv" % month)
    for row in csv.DictReader(io.open(path, encoding="utf-8")):
        f = row["from"]
        if f[:7] != month:
            continue
        d, h, m = int(f[8:10]), int(f[11:13]), int(f[14:16])
        idx = (d - 1) * 48 + h * 2 + (1 if m >= 30 else 0)
        if idx < N_SLOTS:
            ef[idx] = float(row["gco2_per_kwh"])
    return ef


EF = load_ef()


def build_jobs(P):
    """与 simulate.py 完全一致的生成顺序：A（3 次抽样）→ B（无抽样）→ C（2 次抽样）。"""
    random.seed(P["seed"])
    jobs = []
    for k in range(P["n_a"]):
        day = k // 3
        hour = random.choice([7.0, 13.0, 19.0]) + random.uniform(-1.0, 1.0)
        t_arr = (day * 24 + hour) / SLOT_H
        jobs.append({"id": "A%02d" % k, "cls": "A", "nodes": P["nodes_a"],
                     "dur_h": random.uniform(*P["dur_a"]), "arr_slot": int(t_arr),
                     "budget_slots": int(P["defer_a"] / SLOT_H)})
    for d in range(DAYS):
        for k in range(P["n_b_day"]):
            t_arr = (d * 24 + 8.0 + k * (2.0 / 3.0)) / SLOT_H
            jobs.append({"id": "B%02d%d" % (d, k), "cls": "B", "nodes": P["nodes_b"],
                         "dur_h": P["dur_b"], "arr_slot": int(t_arr),
                         "budget_slots": int(P["defer_b"] / SLOT_H)})
    t = 0.0
    while t < DAYS * 24:
        t += random.expovariate(P["lam_c"] / 24.0)
        if t >= DAYS * 24:
            break
        jobs.append({"id": "C%.3f" % t, "cls": "C", "nodes": P["nodes_c"],
                     "dur_h": random.uniform(*P["dur_c"]), "arr_slot": int(t / SLOT_H),
                     "budget_slots": 0})
    jobs.sort(key=lambda j: (j["arr_slot"], j["id"]))
    return jobs


def run(P, policy):
    ef = EF
    p_act = {"A": P["p_idle"] + P["u_a"] * (P["p_max"] - P["p_idle"]),
             "B": P["p_idle"] + P["u_b"] * (P["p_max"] - P["p_idle"]),
             "C": P["p_idle"] + P["u_c"] * (P["p_max"] - P["p_idle"])}
    jobs = build_jobs(P)
    N = P["n_nodes"]
    res = []
    occ = [0] * N_SLOTS                      # 逐时段已占节点数，增量维护

    def occ_at(s):
        return occ[s] if 0 <= s < N_SLOTS else 0

    def fits(s, dur, nodes):
        """作业从 s 起需连续 dur 个时隙都有 nodes 个空闲节点。
        注意：判据里必须是节点数，不是时长——早期版本误把 dur 当节点数比较，
        会让高占用率下的可行起点被误判为不可行（见论文 V-D 的扫描值）。"""
        return all(occ_at(s2) + nodes <= N for s2 in range(s, s + dur))

    for j in jobs:
        n = int(math.ceil(j["dur_h"] / SLOT_H))
        end_cap = j["arr_slot"] + j["budget_slots"]
        if policy == "fifo" or j["cls"] == "C":
            s = j["arr_slot"]
            while occ_at(s) + j["nodes"] > N:
                s += 1
            start = s
        elif policy == "time_aware":
            start = None
            for s in range(j["arr_slot"], end_cap + 1):
                h = ((s % N_SLOTS) * SLOT_H) % 24.0
                if ((h >= 22.0) or (h < 6.0 - SLOT_H)) and occ_at(s) + j["nodes"] <= N:
                    start = s
                    break
            if start is None:
                s = j["arr_slot"]
                while s <= end_cap and occ_at(s) + j["nodes"] > N:
                    s += 1
                start = min(s, end_cap)
        else:  # carbon_aware
            best_s, best_v = None, None
            for s in range(j["arr_slot"], end_cap + 1):
                if not fits(s, n, j["nodes"]):
                    continue
                v = sum(ef[(s2) % N_SLOTS] for s2 in range(s, s + n)) / n
                if best_v is None or v < best_v:
                    best_s, best_v = s, v
            start = best_s if best_s is not None else j["arr_slot"]
        for s2 in range(start, min(start + n, N_SLOTS)):
            occ[s2] += j["nodes"]
        res.append({"id": j["id"], "cls": j["cls"], "nodes": j["nodes"],
                    "start": start, "dur": n, "end": start + n, "arr": j["arr_slot"],
                    "power": j["nodes"] * p_act[j["cls"]]})

    slot_power = [0.0] * N_SLOTS
    slot_nodes = [0] * N_SLOTS
    for r in res:
        for s in range(r["start"], min(r["end"], N_SLOTS)):
            slot_power[s] += r["power"]
            slot_nodes[s] += r["nodes"]
    energy = carbon = 0.0
    for s in range(N_SLOTS):
        it = slot_power[s] + max(0, N - slot_nodes[s]) * P["p_idle"]
        e = it * P["pue"] * SLOT_H
        energy += e
        carbon += e * ef[s] / 1000.0
    node_hours = sum(r["nodes"] * r["dur"] * SLOT_H for r in res)
    delays = [(r["start"] - r["arr"]) * SLOT_H for r in res if r["cls"] == "A"]
    return {"energy": energy, "carbon": carbon, "node_hours": node_hours,
            "occupancy": node_hours / (N * 720),
            "delay_mean": sum(delays) / len(delays) if delays else 0.0,
            "makespan": max(r["end"] for r in res) * SLOT_H, "res": res}


SEEDS = list(range(42, 72))      # 30 个种子（42–71）


def pair(seeds=SEEDS, **kw):
    """每个配置跑 len(seeds) 次，返回减排等指标的均值与极值。"""
    reds, occs, ens, cfs, dly = [], [], [], [], []
    for sd in seeds:
        P = copy.deepcopy(DEFAULT)
        P.update(kw)
        P["seed"] = sd
        f = run(P, "fifo")
        c = run(P, "carbon_aware")
        reds.append((1 - c["carbon"] / f["carbon"]) * 100)
        occs.append(f["occupancy"] * 100)
        ens.append(f["energy"])
        cfs.append(f["carbon"])
        dly.append(c["delay_mean"])
    m = sum(reds) / len(reds)
    sd_ = (sum((r - m) ** 2 for r in reds) / len(reds)) ** 0.5
    return {"occupancy": round(sum(occs) / len(occs), 1),
            "energy": round(sum(ens) / len(ens)),
            "carbon_fifo": round(sum(cfs) / len(cfs), 1),
            "reduction": round(m, 2),
            "reduction_min": round(min(reds), 2),
            "reduction_max": round(max(reds), 2),
            "reduction_sd": round(sd_, 2),
            "delay_mean": round(sum(dly) / len(dly), 2),
            "delay_min": round(min(dly), 2),
            "delay_max": round(max(dly), 2),
            "delay_ok": sum(1 for d in dly if d <= 12.0)}


def scale_load(k):
    """按同一比例放大/缩小三类作业，改变占用率但保持构成。"""
    return dict(n_a=max(6, int(round(60 * k))),
                n_b_day=max(1, int(round(8 * k))),
                lam_c=12.0 * k)


rows = []
base = pair()
print("基线（30 种子均值）：占用 %.1f%%，碳 %.1f kg，减排 %.2f%%（%.2f–%.2f，sd %.2f）"
      % (base["occupancy"], base["carbon_fifo"], base["reduction"],
         base["reduction_min"], base["reduction_max"], base["reduction_sd"]))
one = pair(seeds=[42])
assert abs(one["reduction"] - 3.27) < 0.05, "seed 42 未复现 3.27%，停止"
assert abs(one["carbon_fifo"] - 3971.6) < 1.0, "seed 42 碳总量不符，停止"
rows.append(dict(dim="baseline", value="as reported", **base))

for k in (0.5, 1.0, 1.7, 2.6, 3.4):
    r = pair(**scale_load(k))
    rows.append(dict(dim="occupancy", value="load x%.1f" % k, **r))
for pi in (0.20, 0.30, 0.50):
    r = pair(p_idle=pi)
    rows.append(dict(dim="idle/max", value="%.2f" % pi, **r))
for na in (30, 120, 180):
    r = pair(n_a=na)
    rows.append(dict(dim="deferrable", value="A=%d" % na, **r))
for d in (6.0, 12.0, 22.0, 23.0, 48.0, 168.0):
    r = pair(defer_a=d)
    rows.append(dict(dim="budget", value="%g h" % d, **r))


def bisect5(fn, lo, hi, iters=6):
    """区间两端减排分居 5% 两侧，二分求穿越点对应的参数值。"""
    rlo = fn(lo)["reduction"]
    rhi = fn(hi)["reduction"]
    if (rlo - 5.0) * (rhi - 5.0) > 0:
        raise SystemExit("区间未跨越 5%%：%.2f / %.2f" % (rlo, rhi))
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        rm = fn(mid)["reduction"]
        if (rm - 5.0) * (rlo - 5.0) > 0:
            lo, rlo = mid, rm
        else:
            hi, rhi = mid, rm
    return 0.5 * (lo + hi)


k5 = bisect5(lambda k: pair(**scale_load(k)), 1.0, 1.7)
pi5 = bisect5(lambda x: pair(p_idle=x), 0.20, 0.30)
na5 = bisect5(lambda x: pair(n_a=int(round(x))), 60, 120)
d5 = bisect5(lambda x: pair(defer_a=x), 48.0, 168.0)


def def_share(na):
    """可延迟类（A+B）占设施能耗的比例，口径同正文 30.9%。"""
    vals = []
    for sd in SEEDS:
        P = copy.deepcopy(DEFAULT)
        P["n_a"] = na
        P["seed"] = sd
        r = run(P, "fifo")
        e = sum(j["power"] * min(j["dur"], N_SLOTS) * SLOT_H * P["pue"]
                for j in r["res"] if j["cls"] in ("A", "B"))
        vals.append(100.0 * e / r["energy"])
    return round(sum(vals) / len(vals), 1)


cross = {
    "occupancy_5pct": round(pair(**scale_load(k5))["occupancy"], 1),
    "load_scale_5pct": round(k5, 2),
    "idle_ratio_5pct": round(pi5, 3),
    "deferrable_share_5pct": def_share(int(round(na5))),
    "n_a_5pct": int(round(na5)),
    "budget_h_5pct": round(d5, 1),
    "budget_delay_h_5pct": round(pair(defer_a=d5)["delay_mean"], 1),
    "deferrable_share_values": dict(
        ("n_a=%d" % na, def_share(na)) for na in (30, 60, 120, 180)),
}
print("\n5%% 穿越点：", json.dumps(cross, ensure_ascii=False))

# ---- 二维判据区域：固定 idle/max，占用率升到多少才越过 5% ----
region = []
for pi in (0.20, 0.30, 0.40, 0.50):
    lo_red = pair(p_idle=pi, **scale_load(0.5))["reduction"]
    hi_red = pair(p_idle=pi, **scale_load(3.4))["reduction"]
    if lo_red >= 5.0:
        region.append({"idle_ratio": pi, "occupancy_5pct": None,
                       "note": "already above 5% at 8.9% occupancy"})
        print("idle/max %.2f：8.9%% 占用已过 5%%（%.2f%%）" % (pi, lo_red))
        continue
    if hi_red < 5.0:
        region.append({"idle_ratio": pi, "occupancy_5pct": None,
                       "note": "not crossed up to 61.5% occupancy"})
        print("idle/max %.2f：61.5%% 占用仍未过 5%%（%.2f%%）" % (pi, hi_red))
        continue
    k = bisect5(lambda kk: pair(p_idle=pi, **scale_load(kk)), 0.5, 3.4)
    occ = pair(p_idle=pi, **scale_load(k))["occupancy"]
    region.append({"idle_ratio": pi, "occupancy_5pct": occ})
    print("idle/max %.2f：5%% 出现在占用 %.1f%%" % (pi, occ))
io.open(os.path.join(BASE, "sensitivity_region.json"), "w", encoding="utf-8").write(
    json.dumps(region, ensure_ascii=False, indent=2))

with io.open(os.path.join(BASE, "sensitivity.csv"), "w", encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=["dim", "value", "occupancy", "energy",
                                       "carbon_fifo", "reduction", "reduction_min",
                                       "reduction_max", "reduction_sd", "delay_mean",
                                       "delay_min", "delay_max", "delay_ok"])
    w.writeheader()
    w.writerows(rows)
io.open(os.path.join(BASE, "sensitivity.json"), "w", encoding="utf-8").write(
    json.dumps(rows, ensure_ascii=False, indent=2))
io.open(os.path.join(BASE, "sensitivity_crossings.json"), "w", encoding="utf-8").write(
    json.dumps(cross, ensure_ascii=False, indent=2))

print("\n%-12s %-10s %8s %10s %9s" % ("维度", "取值", "占用率", "减排", "A 延迟"))
for r in rows:
    print("%-12s %-10s %7.1f%% %9.2f%% %8.1f h" % (
        r["dim"], r["value"], r["occupancy"], r["reduction"], r["delay_mean"]))
print("\n已写 sensitivity.csv / sensitivity.json")

# -*- coding: utf-8 -*-
"""ceiling_incremental.py —— 论文二“可搬迁上限”的规范口径（修正版）。

为什么需要这个脚本
------------------
旧口径把作业的**全部能耗**当作可搬走：ceiling = a_e·(EF̄ − EF_min)。
但设施模型里作业搬走后，原节点退回 idle 功率（idle = N − busy），
所以真正被搬走的是增量功率 (p_act − p_idle)，不是 p_act。

恒等式（本脚本会自检）：
    实际减排 = Σ_j (p_j − p_idle)·n_j·dur_j·Δt·η_PUE·(EF̄_FIFO,j − EF̄_policy,j)
该式与 results.json 的 carbon_fifo − carbon_carbon_aware 必须完全相等。

输出 ceiling_incremental.json，供正文、Fig. 4/5 与 verify_paper2.py 共用。
用法：python experiments/carbon_sim/ceiling_incremental.py
"""
import csv
import io
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
N, H, PUE, P_IDLE, P_MAX, NN = 1440, 0.5, 1.40, 0.40, 1.00, 64
U = {"A": 0.85, "B": 0.75, "C": 0.50}
P = {k: P_IDLE + U[k] * (P_MAX - P_IDLE) for k in U}
DEFER_SLOTS = {"A": 48, "B": 12}          # 24 h / 6 h
MONTHS = ["2025-01", "2025-03", "2025-04", "2025-05", "2025-06", "2025-07",
          "2025-08", "2025-09", "2025-10", "2025-11", "2025-12"]   # 2025-02 仅 28 天


def load_ef(ym):
    ef = [None] * N
    path = os.path.join(BASE, "uk_ci_%s.csv" % ym)
    for row in csv.DictReader(io.open(path, encoding="utf-8")):
        f = row["from"]
        if f[:7] != ym:
            continue
        d, h, m = int(f[8:10]), int(f[11:13]), int(f[14:16])
        idx = (d - 1) * 48 + h * 2 + (1 if m >= 30 else 0)
        if idx < N:
            ef[idx] = float(row["gco2_per_kwh"])
    assert all(v is not None for v in ef), "序列空洞 %s" % ym
    return ef


def load_jobs(pol):
    return [{"id": r["id"], "cls": r["cls"], "nodes": int(r["nodes"]),
             "arr": int(r["arr_slot"]), "start": int(r["start_slot"]),
             "dur": int(r["dur_slots"])}
            for r in csv.DictReader(io.open(os.path.join(BASE, "jobs_%s.csv" % pol),
                                            encoding="utf-8"))]


def win_mean(ef, s, n):
    return sum(ef[(s + i) % N] for i in range(n)) / n


def analyse(ym):
    ef = load_ef(ym)
    res = json.load(io.open(os.path.join(BASE, "results_%s.json" % ym), encoding="utf-8"))
    tot = res["carbon_fifo_kg"]
    fifo, ca = load_jobs("fifo"), load_jobs("carbon_aware")
    mca = {j["id"]: j for j in ca}
    perfect = budget = identity = 0.0
    for j in fifo:
        if j["cls"] not in DEFER_SLOTS:
            continue
        n, b = j["dur"], DEFER_SLOTS[j["cls"]]
        inc = j["nodes"] * (P[j["cls"]] - P_IDLE) * n * H * PUE   # 可搬迁增量 kWh
        ef0 = win_mean(ef, j["start"], n)
        best = min(win_mean(ef, s, n) for s in range(j["arr"], j["arr"] + b + 1))
        perfect += inc * (ef0 - min(ef)) / 1000.0
        budget += inc * (ef0 - best) / 1000.0
        identity += inc * (ef0 - win_mean(ef, mca[j["id"]]["start"], n)) / 1000.0
    # 只有 11 月保存了逐作业记录，可与恒等式逐项对照；其余六个月的调度结果
    # 只存了汇总值，因此只算解析上限，不做恒等式自检。
    if ym == "2025-11":
        assert abs(identity - (tot - res["carbon_carbon_kg"])) < 0.05, \
            "恒等式不成立：%s %.3f vs %.3f" % (ym, identity, tot - res["carbon_carbon_kg"])
    return {"month": ym,
            "achieved_pct": round(res["reduction_carbon_aware_pct"], 2),
            "perfect_pct": round(perfect / tot * 100, 2),
            "budget_pct": round(budget / tot * 100, 2),
            "attainment_pct": round(res["reduction_carbon_aware_pct"] / (budget / tot * 100) * 100, 1),
            "identity_kg": round(identity, 2)}


months = [analyse(m) for m in MONTHS]
nov = [m for m in months if m["month"] == "2025-11"][0]

# ---- 11 月口径细节：A 单独 / A+B，以及容量是否真的卡住
ef = load_ef("2025-11")
fifo, ca = load_jobs("fifo"), load_jobs("carbon_aware")
res = json.load(io.open(os.path.join(BASE, "results.json"), encoding="utf-8"))
tot = res["fifo"]["carbon_kg"]
perf = {}
for only in ("A", "AB"):
    s = 0.0
    for j in fifo:
        if j["cls"] not in (("A",) if only == "A" else ("A", "B")):
            continue
        n = j["dur"]
        inc = j["nodes"] * (P[j["cls"]] - P_IDLE) * n * H * PUE
        s += inc * (win_mean(ef, j["start"], n) - min(ef)) / 1000.0
    perf[only] = round(s / tot * 100, 2)


def peak_nodes(J):
    occ = [0] * N
    for j in J:
        for t in range(j["start"], j["start"] + j["dur"]):
            occ[t] += j["nodes"]
    return max(occ)


# ---- 作业台账（贡献 1 的实证）
per_job = []
for j in fifo:
    n = j["dur"]
    p = P[j["cls"]]
    e = j["nodes"] * p * n * H * PUE
    c = sum(j["nodes"] * p * H * PUE * ef[t] / 1000.0 for t in range(j["start"], j["start"] + n))
    per_job.append({"id": j["id"], "cls": j["cls"], "kwh": e, "kg": c})
ledger = sum(x["kg"] for x in per_job)
a_kg = sum(x["kg"] for x in per_job if x["cls"] == "A")
c_kg = sum(x["kg"] for x in per_job if x["cls"] == "C")
b_kg = ledger - a_kg - c_kg
a_sorted = sorted(x["kg"] for x in per_job if x["cls"] == "A")
c_sorted = sorted(x["kg"] for x in per_job if x["cls"] == "C")
top10 = sum(sorted((x["kg"] for x in per_job), reverse=True)[:10])
mx = max(per_job, key=lambda x: x["kg"])
mx_ca = [x for x in load_jobs("carbon_aware") if x["id"] == mx["id"]][0]
mx_kg_ca = sum(mx_ca["nodes"] * P[mx_ca["cls"]] * H * PUE * ef[t] / 1000.0
               for t in range(mx_ca["start"], mx_ca["start"] + mx_ca["dur"]))

out = {
    "months": months,
    "nov": {
        "perfect_A_pct": perf["A"],
        "perfect_AB_pct": perf["AB"],
        "budget_AB_pct": nov["budget_pct"],
        "achieved_pct": nov["achieved_pct"],
        "idle_backfill_ratio": round((P["A"] - P_IDLE) / P["A"], 3),
        "peak_nodes_fifo": peak_nodes(fifo),
        "peak_nodes_carbon_aware": peak_nodes(ca),
        "capacity_binding": peak_nodes(ca) >= NN,
    },
    "ledger": {
        "total_job_kg": round(ledger, 1),
        "idle_kg": round(res["_decomposition"]["idle_carbon_kg"], 1),
        "A_kg": round(a_kg, 1),
        "A_share_of_ledger_pct": round(a_kg / ledger * 100, 1),
        "B_kg": round(b_kg, 1),
        "C_kg": round(c_kg, 1),
        "C_share_of_ledger_pct": round(c_kg / ledger * 100, 1),
        "A_min_kg": round(a_sorted[0], 1),
        "A_median_kg": round(a_sorted[len(a_sorted) // 2], 1),
        "A_max_kg": round(a_sorted[-1], 1),
        "C_median_kg": round(c_sorted[len(c_sorted) // 2], 2),
        "top10_share_pct": round(top10 / ledger * 100, 1),
        "largest": {"id": mx["id"], "kwh": round(mx["kwh"], 1),
                    "kg_fifo": round(mx["kg"], 1), "kg_carbon_aware": round(mx_kg_ca, 1)},
    },
}
path = os.path.join(BASE, "ceiling_incremental.json")
io.open(path, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=2))
print("已写出", path)
for m in months:
    print("  %s 实际 %.2f%%  完美上限 %.2f%%  预算上限 %.2f%%  达成 %.0f%%" % (
        m["month"], m["achieved_pct"], m["perfect_pct"], m["budget_pct"], m["attainment_pct"]))
print("11 月：A 单独完美上限 %.2f%% ｜ A+B %.2f%% ｜ 增量占额定功率 %.1f%%" % (
    out["nov"]["perfect_A_pct"], out["nov"]["perfect_AB_pct"],
    out["nov"]["idle_backfill_ratio"] * 100))
print("峰值并发：FIFO %d 节点，碳感知 %d 节点（上限 %d）" % (
    out["nov"]["peak_nodes_fifo"], out["nov"]["peak_nodes_carbon_aware"], NN))
print("作业台账：%.1f kg（A 类 %.1f kg = %.1f%%，C 类 %.1f kg = %.1f%%，前 10 占 %.1f%%）" % (
    out["ledger"]["total_job_kg"], out["ledger"]["A_kg"], out["ledger"]["A_share_of_ledger_pct"],
    out["ledger"]["C_kg"], out["ledger"]["C_share_of_ledger_pct"], out["ledger"]["top10_share_pct"]))
print("最大单作业 %s：%.1f kWh，%.1f kg → %.1f kg" % (
    out["ledger"]["largest"]["id"], out["ledger"]["largest"]["kwh"],
    out["ledger"]["largest"]["kg_fifo"], out["ledger"]["largest"]["kg_carbon_aware"]))

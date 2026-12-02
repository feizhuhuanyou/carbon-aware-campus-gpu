# -*- coding: utf-8 -*-
"""下载 UK National Grid ESO 多个月份的半小时碳强度实测值（用于离散度稳健性检验）。

为什么用同一张电网的多个真实月份，而不是再找一张外国电网：
  1. 本机网络只能稳定访问 UK NESO（丹麦 Energinet 被代理证书链拦截，
     爱尔兰 smartgriddashboard 404，西班牙 REE 403）；
  2. 更重要的是方法学：换国家会同时改变「均值水平 + 日内形状 + 离散度」三个因素，
     无法把差异归因到离散度；同一电网逐月变化则只动离散度这一个因素（季节/天气），
     平台参数、负载、随机种子全部固定 —— 这才是有控制的对比；
  3. 全部为 actual 实测值，不引入任何合成或换算假设。

只下载、不改动任何已有文件。每月按 7 天分段拉取（与 fetch_ci.py 同法）。
输出 uk_ci_YYYY-MM.csv，列与既有 uk_ci_2025-11.csv 完全一致。
"""
import csv
import datetime as dt
import io
import json
import os
import sys
import time
import urllib.request

BASE = "https://api.carbonintensity.org.uk/intensity/{frm}/{to}"
OUTDIR = r"D:/猪的课题研究/人机结合冲顶刊/experiments/carbon_sim"

MONTHS = ["2025-01", "2025-03", "2025-05", "2025-07", "2025-08", "2025-10"]
if len(sys.argv) > 1:                      # 可按需指定月份：python fetch_ci_months.py 2025-04 ...
    MONTHS = sys.argv[1:]

for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
    os.environ.pop(k, None)

HEADERS = {"User-Agent": "campus-carbon-sim/1.0 (academic use)"}


def fetch_segment(frm, to):
    url = BASE.format(frm=frm, to=to)
    last = None
    for _ in range(4):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=45) as r:
                return json.loads(r.read().decode())["data"]
        except Exception as e:
            last = e
            time.sleep(3)
    raise SystemExit("segment failed %s -> %s : %s" % (frm, to, last))


def fetch_month(ym):
    y, m = int(ym[:4]), int(ym[5:7])
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    month_end = dt.date(ny, nm, 1)
    rows, seen = [], set()
    start = dt.date(y, m, 1)
    while start < month_end:
        end = min(start + dt.timedelta(days=7), month_end)
        data = fetch_segment("%sT00:00Z" % start.isoformat(),
                             "%sT00:00Z" % end.isoformat())
        for rec in data:
            f, t = rec["from"], rec["to"]
            inten = rec["intensity"]
            val = inten.get("actual")
            kind = "actual" if val is not None else "forecast"
            if val is None:
                val = inten.get("forecast")
            if val is None:
                continue
            if (f, t) in seen:
                continue
            seen.add((f, t))
            rows.append((f, t, val, kind))
        start = end
        time.sleep(1)
    rows.sort(key=lambda x: x[0])
    return rows


summary = []
for ym in MONTHS:
    rows = fetch_month(ym)
    f3 = "%s-" % ym
    rows_m = [r for r in rows if r[0].startswith(f3)]   # 只取「起始时刻落在本月」的时隙
    vals = [r[2] for r in rows_m]
    n_act = sum(1 for r in rows_m if r[3] == "actual")
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals) / len(vals)
    cv = (var ** 0.5) / mean
    p = os.path.join(OUTDIR, "uk_ci_%s.csv" % ym)
    with io.open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["from", "to", "gco2_per_kwh", "kind"])
        w.writerows(rows_m)
    summary.append((ym, len(rows_m), n_act, min(vals), max(vals), mean, cv))
    print("%s  时段 %4d  actual %4d  min %3d  max %3d  mean %6.1f  CV %.3f"
          % (ym, len(rows_m), n_act, min(vals), max(vals), mean, cv))

print("\n已写出 %d 个 CSV；2025-11 为论文基线月（既有 uk_ci_2025-11.csv）"
      % len(MONTHS))

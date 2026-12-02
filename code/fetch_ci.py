# -*- coding: utf-8 -*-
"""下载 UK National Grid ESO 半小时碳强度实况数据（2025-11 整月），存 CSV。"""
import requests
import csv
import io
import time

BASE = "https://api.carbonintensity.org.uk/intensity/{frm}/{to}"
HEADERS = {"User-Agent": "campus-carbon-sim/1.0 (academic use)"}

# 按 7 天一段拉 2025-11-01 ~ 2025-12-01
segments = []
start_days = [1, 8, 15, 22, 29]
for d in start_days:
    frm = f"2025-11-{d:02d}T00:00Z"
    end_d = min(d + 6, 30)
    end_month = 11 if d + 6 <= 30 else 12
    end_day = 1 if d + 6 > 30 else d + 7
    to = f"2025-{end_month:02d}-{end_day:02d}T00:00Z"
    segments.append((frm, to))

rows = []
seen = set()
for frm, to in segments:
    url = BASE.format(frm=frm, to=to)
    for attempt in range(3):
        try:
            r = requests.get(url, headers=HEADERS, timeout=30,
                             proxies={"http": None, "https": None})
            r.raise_for_status()
            break
        except Exception as e:
            print("retry", frm, type(e).__name__)
            time.sleep(3)
    else:
        raise SystemExit(f"segment failed: {frm}")
    data = r.json()["data"]
    for rec in data:
        f, t = rec["from"], rec["to"]
        inten = rec["intensity"]
        actual = inten.get("actual")
        if actual is None:
            actual = inten.get("forecast")  # 个别时段无实况则用官方预测值并标记
            kind = "forecast"
        else:
            kind = "actual"
        key = (f, t)
        if key in seen:
            continue
        seen.add(key)
        rows.append((f, t, actual, kind))
    print(frm, "->", to, "累计", len(rows))
    time.sleep(1)

rows.sort(key=lambda x: x[0])
with io.open(r"D:/猪的课题研究/人机结合冲顶刊/experiments/carbon_sim/uk_ci_2025-11.csv",
             "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["from", "to", "gco2_per_kwh", "kind"])
    w.writerows(rows)

n_actual = sum(1 for r in rows if r[3] == "actual")
vals = [r[2] for r in rows]
print("总时段:", len(rows), "| actual:", n_actual, "| forecast:", len(rows) - n_actual)
print("min/max/mean:", min(vals), max(vals), round(sum(vals) / len(vals), 1))

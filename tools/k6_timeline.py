"""Summarise a k6 CSV result file into fixed time buckets.

    python3 tools/k6_timeline.py loadtest/results/spike.csv 30

For each bucket it prints the request rate, error rate, latency percentiles,
the number of virtual users and how many distinct Function App instances
answered (from the X-Served-By header). This turns one load test into a
timeline that shows when latency rose and when the platform scaled out.
"""

from __future__ import annotations

import csv
import math
import sys
from collections import defaultdict
from urllib.parse import parse_qs


def percentile(values: list[float], p: float) -> float:
    if not values:
        return float("nan")
    ordered = sorted(values)
    k = max(0, math.ceil(p / 100 * len(ordered)) - 1)
    return ordered[k]


def timeline(path: str, bucket_s: int = 30) -> list[dict]:
    buckets: dict[int, dict] = defaultdict(lambda: {
        "reqs": 0, "failed": 0, "durations": [], "vus": 0, "instances": set()})
    start = None
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            ts = int(float(row["timestamp"]))
            start = ts if start is None else min(start, ts)
            b = buckets[ts]
            name, value = row["metric_name"], float(row["metric_value"])
            if name == "http_reqs":
                b["reqs"] += 1
            elif name == "http_req_failed":
                b["failed"] += int(value)
            elif name == "http_req_duration" and row.get("name") != "warmup":
                b["durations"].append(value)
            elif name == "vus":
                b["vus"] = max(b["vus"], int(value))
            elif name == "served_by":
                inst = parse_qs(row.get("extra_tags") or "").get("inst", ["?"])[0]
                b["instances"].add(inst)
    if start is None:
        return []
    merged: dict[int, dict] = {}
    for ts, b in buckets.items():
        key = (ts - start) // bucket_s
        m = merged.setdefault(key, {"reqs": 0, "failed": 0, "durations": [], "vus": 0, "instances": set()})
        m["reqs"] += b["reqs"]
        m["failed"] += b["failed"]
        m["durations"] += b["durations"]
        m["vus"] = max(m["vus"], b["vus"])
        m["instances"] |= b["instances"]
    rows = []
    for key in sorted(merged):
        m = merged[key]
        rows.append({
            "t": f"{key * bucket_s // 60}:{key * bucket_s % 60:02d}",
            "rps": m["reqs"] / bucket_s,
            "err_pct": 100 * m["failed"] / m["reqs"] if m["reqs"] else 0.0,
            "p50": percentile(m["durations"], 50),
            "p95": percentile(m["durations"], 95),
            "max": max(m["durations"]) if m["durations"] else float("nan"),
            "vus": m["vus"],
            "instances": len(m["instances"] - {"none", "?"}),
        })
    return rows


def main() -> None:
    path = sys.argv[1]
    bucket_s = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    rows = timeline(path, bucket_s)
    print(f"{'time':>6} {'req/s':>7} {'err%':>6} {'p50ms':>7} {'p95ms':>7} {'maxms':>7} {'VUs':>5} {'inst':>5}")
    for r in rows:
        print(f"{r['t']:>6} {r['rps']:7.1f} {r['err_pct']:6.2f} {r['p50']:7.0f} {r['p95']:7.0f} "
              f"{r['max']:7.0f} {r['vus']:5d} {r['instances']:5d}")
    if rows:
        peak = max(rows, key=lambda r: r["rps"])
        print(f"peak: {peak['rps']:.1f} req/s at {peak['t']} (p95 {peak['p95']:.0f} ms, "
              f"{peak['instances']} instances); max instances seen: {max(r['instances'] for r in rows)}")


if __name__ == "__main__":
    main()

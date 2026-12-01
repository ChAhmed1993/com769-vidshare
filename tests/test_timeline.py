import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "k6_timeline", Path(__file__).resolve().parents[1] / "tools" / "k6_timeline.py")
k6_timeline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(k6_timeline)

HEADER = ("metric_name,timestamp,metric_value,check,error,error_code,expected_response,group,"
          "method,name,proto,scenario,service,status,subproto,tls_version,url,extra_tags,metadata\n")


def row(metric, ts, value, name="", extra=""):
    return f"{metric},{ts},{value},,,,,,GET,{name},,,,200,,,,{extra},\n"


def test_timeline_buckets_rates_latency_and_instances(tmp_path):
    lines = [HEADER]
    for t in (1000, 1001):           # first 10-second bucket: 2 requests, 1 instance
        lines += [row("http_reqs", t, 1), row("http_req_failed", t, 0),
                  row("http_req_duration", t, 100, "feed"), row("served_by", t, 1, "feed", "inst=aaaa")]
    lines.append(row("http_req_duration", 1002, 5000, "warmup"))   # warm-up is excluded
    for t in (1010, 1011, 1012, 1013):  # second bucket: 4 requests, 1 failed, 2 instances
        lines += [row("http_reqs", t, 1), row("http_req_failed", t, 1 if t == 1013 else 0),
                  row("http_req_duration", t, 200 + (t - 1010) * 100, "video")]
    lines += [row("served_by", 1010, 1, "feed", "inst=aaaa"), row("served_by", 1011, 1, "feed", "inst=bbbb"),
              row("vus", 1012, 7)]
    f = tmp_path / "r.csv"
    f.write_text("".join(lines))

    rows = k6_timeline.timeline(str(f), 10)

    assert [r["t"] for r in rows] == ["0:00", "0:10"]
    assert rows[0]["rps"] == 0.2 and rows[0]["max"] == 100 and rows[0]["instances"] == 1
    assert rows[1]["rps"] == 0.4 and rows[1]["err_pct"] == 25.0
    assert rows[1]["p95"] == 500 and rows[1]["vus"] == 7 and rows[1]["instances"] == 2


def test_percentile_nearest_rank():
    assert k6_timeline.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10
    assert k6_timeline.percentile([1, 2, 3, 4], 50) == 2

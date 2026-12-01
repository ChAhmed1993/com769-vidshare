"""Monthly cost model for VidShare at different audience sizes.

    python3 tools/cost_model.py            # prints the tables used in docs/cost.md

Prices: Azure Retail Prices API, region francecentral, USD, pulled on
1 Dec 2026 with tools/azure_prices.py (workflow "Azure prices"). Usage per user
is an explicit assumption (see USAGE) so the model can be re-run with other
numbers. Results are estimates, not quotes.
"""

from __future__ import annotations

# ---- prices (USD) -------------------------------------------------------
FLEX_GBS = 0.000026          # on-demand execution time per GB-s, after free grant
FLEX_GBS_FREE = 100_000      # GB-s per month
FLEX_EXEC_PER_M = 0.40       # per million executions ($0.000004 per 10)
FLEX_EXEC_FREE = 250_000
COSMOS_100RU_HOUR = 0.01     # standard provisioned; free tier covers 1,000 RU/s + 25 GB
BLOB_GB_MONTH = 0.0192       # Hot LRS
BLOB_READ_10K = 0.0047
BLOB_WRITE_10K = 0.059
EGRESS_TIERS = [             # internet egress (Microsoft network), GB thresholds -> $/GB
    (0, 0.0), (100, 0.087), (10_335, 0.083), (51_295, 0.07), (153_695, 0.05)]
LANGUAGE_PER_1K = 1.00       # sentiment, Standard text records (F0: 5,000/month free)
VISION_PER_1K = 1.00 + 1.50  # Image Analysis: tags (group 1) + caption (group 2), first tier
SAFETY_PER_1K = 0.375        # Content Safety, Standard text records (F0: 5,000/month free)
AI_FREE = 5_000              # F0 monthly allowance per service (also rate-limited)
LOGS_GB = 2.76               # Log Analytics ingestion after 5 GB/month free
LOGS_FREE_GB = 5
REDIS_STD_C0_HOUR = 0.069    # Azure Cache for Redis Standard C0 (2 nodes)
HOURS = 730

# ---- usage assumptions per monthly active user (MAU) --------------------
USAGE = {
    "sessions": 20,              # app opens per month
    "views_per_session": 10,     # videos watched per session
    "mb_per_view": 5,            # ~30 s of 720p video actually streamed
    "range_reads_per_view": 4,   # HTTP range requests per video view
    "uploads": 0.2,              # 1 in 5 users uploads 1 video a month
    "mb_per_upload": 20,
    "comments": 1,
    "server_seconds_per_request": 0.1,   # upper bound; concurrency 8 shares billed time
    "instance_gb": 2,                    # Flex instance memory (2,048 MB)
    "telemetry_mb": 1,                   # Application Insights per user before sampling
}


def api_requests(u: dict) -> float:
    # per session: 1 feed page + (video + comments) per view + ~2 static files
    return u["sessions"] * (1 + 2 * u["views_per_session"] + 2)


def egress_cost(gb: float) -> float:
    cost = 0.0
    for i, (start, price) in enumerate(EGRESS_TIERS):
        end = EGRESS_TIERS[i + 1][0] if i + 1 < len(EGRESS_TIERS) else float("inf")
        if gb > start:
            cost += (min(gb, end) - start) * price
    return cost


def ai_cost(calls: float, per_1k: float) -> float:
    return 0.0 if calls <= AI_FREE else calls / 1000 * per_1k


def monthly(mau: int, u: dict = USAGE, redis: bool = False) -> dict[str, float]:
    req = api_requests(u) * mau + u["uploads"] * mau            # + queue jobs
    gbs = api_requests(u) * mau * u["server_seconds_per_request"] * u["instance_gb"]
    views = u["sessions"] * u["views_per_session"] * mau
    stored_gb = u["uploads"] * u["mb_per_upload"] * mau / 1024  # one month of uploads
    egress_gb = views * u["mb_per_view"] / 1024
    comments = u["comments"] * mau
    uploads = u["uploads"] * mau
    logs_gb = u["telemetry_mb"] * mau / 1024
    c = {
        "Functions (executions)": max(0, req - FLEX_EXEC_FREE) / 1e6 * FLEX_EXEC_PER_M,
        "Functions (compute GB-s)": max(0, gbs - FLEX_GBS_FREE) * FLEX_GBS,
        "Cosmos DB (free tier)": 0.0,
        "Blob storage + operations": stored_gb * BLOB_GB_MONTH
        + views * u["range_reads_per_view"] / 1e4 * BLOB_READ_10K + uploads * 4 / 1e4 * BLOB_WRITE_10K,
        "Video egress (bandwidth)": egress_cost(egress_gb),
        "AI Vision (per upload)": ai_cost(uploads, VISION_PER_1K),
        "AI Language (per comment)": ai_cost(comments, LANGUAGE_PER_1K),
        "AI Content Safety": ai_cost(comments + uploads, SAFETY_PER_1K),
        "Application Insights": max(0, logs_gb - LOGS_FREE_GB) * LOGS_GB,
    }
    if redis:
        c["Redis cache (Standard C0)"] = REDIS_STD_C0_HOUR * HOURS
    c["TOTAL"] = sum(c.values())
    c["_req"], c["_egress_gb"], c["_gbs"] = req, egress_gb, gbs
    return c


def main() -> None:
    scenarios = [(1_000, False), (10_000, False), (100_000, True)]
    results = [(m, monthly(m, redis=r)) for m, r in scenarios]
    keys = [k for k in results[-1][1] if not k.startswith("_")]
    print("| Item | " + " | ".join(f"{m:,} MAU" for m, _ in results) + " |")
    print("|---|" + "---|" * len(results))
    for k in keys:
        cells = [f"${r.get(k, 0):,.2f}" if r.get(k, 0) < 100 else f"${r.get(k, 0):,.0f}" for _, r in results]
        name = f"**{k}**" if k == "TOTAL" else k
        print(f"| {name} | " + " | ".join(f"**{c}**" if k == "TOTAL" else c for c in cells) + " |")
    print()
    for m, r in results:
        share = r["Video egress (bandwidth)"] / r["TOTAL"] * 100
        print(f"{m:,} MAU: {r['_req'] / 1e6:.2f} M requests, {r['_gbs']:,.0f} GB-s, "
              f"{r['_egress_gb']:,.0f} GB egress, ${r['TOTAL'] / m:.3f} per user, egress {share:.0f} % of cost")


if __name__ == "__main__":
    main()

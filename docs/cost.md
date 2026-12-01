# Cost model

All prices are **USD retail prices for France Central**, pulled on 1 Dec 2026
from the public Azure Retail Prices API (`tools/azure_prices.py`, GitHub
workflow "Azure prices"). The scenario numbers come from `tools/cost_model.py`,
so they can be re-run with other assumptions. They are estimates, not quotes.

## 1. What the coursework deployment costs today

| Service | SKU used | Free allowance | Our use |
|---|---|---|---|
| Azure Functions (2 apps) | Flex Consumption, on demand | 100,000 GB-s + 250,000 executions / month | demo traffic plus ~330,000 load-test requests on 1 Dec |
| Cosmos DB for NoSQL | free tier, 1,000 RU/s shared database | 1,000 RU/s + 25 GB | < 1 MB of data |
| Blob Storage + Queues | Standard LRS, Hot | none (cents per GB) | a few MB |
| AI Language, Vision, Content Safety | F0 | 5,000 calls / month each (rate-limited) | tens of calls |
| Application Insights | Log Analytics, pay as you go | 5 GB ingestion / month | well below 5 GB |

**Expected bill: about $0** – the only billable item is load-test traffic beyond
the 250,000 free executions ($0.40 per extra million, i.e. cents). To confirm
in the portal: *Cost Management → Cost analysis*.

## 2. Unit prices used

| Meter | Price |
|---|---|
| Functions Flex on-demand execution time | $0.000026 per GB-s (after 100,000 free) |
| Functions Flex executions | $0.40 per million (after 250,000 free) |
| Cosmos DB provisioned throughput | $0.01 per 100 RU/s per hour (autoscale $0.015) |
| Cosmos DB serverless | $0.297 per million RU |
| Cosmos DB storage | $0.3125 per GB-month |
| Blob Hot LRS storage | $0.0192 per GB-month |
| Blob read / write operations | $0.0047 / $0.059 per 10,000 |
| Internet egress | first 100 GB free, then $0.087 → $0.05 per GB (volume tiers) |
| AI Language (sentiment), Standard | $1.00 per 1,000 text records |
| AI Vision Image Analysis | $1.00 (tags) + $1.50 (caption) per 1,000 images |
| AI Content Safety text, Standard | $0.375 per 1,000 text records |
| Log Analytics ingestion | $2.76 per GB (after 5 GB free) |
| Azure Cache for Redis Standard C0 | $0.069 per hour (~$50/month) |
| Azure Front Door Standard | $35 per month base fee + traffic |

## 3. Usage assumptions per monthly active user (MAU)

20 sessions a month, 10 videos watched per session (5 MB streamed each, about
30 s of 720p), 1 comment a month, 1 in 5 users uploads one 20 MB video a month.
That is about **460 API requests and 1 GB of video per user per month**. Server
time is taken as 100 ms per request on a 2 GB instance with no sharing – an
upper bound, because the apps run 8 requests at once per instance.

## 4. Monthly cost by audience size

| Item | 1,000 MAU | 10,000 MAU | 100,000 MAU |
|---|---|---|---|
| Functions (executions) | $0.08 | $1.74 | $18.31 |
| Functions (compute GB-s) | $0.00 | $21.32 | $237 |
| Cosmos DB (free tier) | $0.00 | $0.00 | $0.00 |
| Blob storage + operations | $0.46 | $4.56 | $45.57 |
| **Video egress (bandwidth)** | **$76.26** | **$841** | **$7,535** |
| AI Vision (per upload) | $0.00 | $0.00 | $50.00 |
| AI Language (per comment) | $0.00 | $10.00 | $100 |
| AI Content Safety | $0.00 | $4.50 | $45.00 |
| Application Insights | $0.00 | $13.15 | $256 |
| Redis cache (Standard C0) | – | – | $50.37 |
| **Total per month** | **$76.80** | **$896** | **$8,337** |
| Per user | $0.077 | $0.090 | $0.083 |

## 5. What the model shows

* **Video delivery is 90–99 % of the bill.** Compute, database and AI together
  are small because they are serverless or free-tier and only charge for use.
  This matches real video platforms, where bandwidth is the main cost.
* **Cost grows roughly linearly with users (≈ $0.08 per user per month)** – no
  servers are paid for while idle, which suits a new app with unknown demand
  (Week 9: "an image-upload handler that is idle most of the day doesn't need a
  cluster").
* **The database stays inside the free tier.** 100,000 MAU average about
  18 requests/s (≈ 90 req/s at a 5× evening peak); the breakpoint test showed
  the free 1,000 RU/s handles about 700 req/s. By throughput alone the free tier
  would serve several hundred thousand MAU – but production should get its own
  throughput so staging tests cannot throttle it (see `docs/performance.md`).

## 6. Cost optimisations (ranked by impact)

| Change | Effect at 100,000 MAU |
|---|---|
| Transcode uploads to a lower bitrate / adaptive streaming (e.g. 2.5 MB per view instead of 5) | egress roughly halves: about –$3,500 |
| Put Azure Front Door (CDN) in front of Blob Storage | lower latency worldwide and fewer origin reads; +$35/month base, egress priced per zone – a speed rather than a cost win |
| Run the Function Apps on 512 MB instances instead of 2 GB (offered for Flex Consumption since 2025; needs a memory check under load) | compute GB-s ÷ 4: about –$180 |
| Application Insights sampling or a daily cap | most of the $256 |
| Commitment tiers for the AI services | 30–60 % off AI calls at volume |

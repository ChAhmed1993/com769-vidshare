"""Print current Azure retail prices (USD) for every meter VidShare uses.

    python3 tools/azure_prices.py [region]      # default: francecentral

Source: the public Azure Retail Prices API (https://prices.azure.com), the same
data as the pricing pages and calculator. Run by .github/workflows/prices.yml so
the cost model in docs/cost.md is based on dated, reproducible numbers.
"""

from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request

API = "https://prices.azure.com/api/retail/prices"


def query(odata_filter: str) -> list[dict]:
    url = f"{API}?{urllib.parse.urlencode({'$filter': odata_filter})}"
    items: list[dict] = []
    while url:
        with urllib.request.urlopen(url, timeout=60) as resp:
            page = json.load(resp)
        items += page.get("Items", [])
        url = page.get("NextPageLink")
    return [i for i in items if i.get("type") == "Consumption"]


def show(title: str, items: list[dict], keep=lambda i: True) -> None:
    rows = sorted((i for i in items if keep(i)),
                  key=lambda i: (i["productName"], i["skuName"], i["meterName"], i["tierMinimumUnits"]))
    print(f"\n## {title} ({len(rows)} meters)")
    for i in rows:
        print(f"{i['productName']} | {i['skuName']} | {i['meterName']} | {i['unitOfMeasure']} | "
              f"tier>={i['tierMinimumUnits']:g} | ${i['retailPrice']:.8g}")


def main() -> None:
    region = sys.argv[1] if len(sys.argv) > 1 else "francecentral"
    r = f"armRegionName eq '{region}'"
    print(f"# Azure retail prices, region {region}, currency USD")

    show("Azure Functions", query(f"serviceName eq 'Functions' and {r}"))

    show("Azure Cosmos DB", query(f"serviceName eq 'Azure Cosmos DB' and {r}"),
         lambda i: any(k in i["meterName"] for k in ("RU", "Data Stored", "Request Unit"))
         and "Multi" not in i["meterName"] and "Analytical" not in i["meterName"])

    show("Blob Storage (Hot LRS)", query(f"serviceName eq 'Storage' and {r} and skuName eq 'Hot LRS'"),
         lambda i: "Blob" in i["productName"] and "Data Lake" not in i["productName"])

    show("Storage queues (LRS)", query(f"serviceName eq 'Storage' and {r} and contains(productName, 'Queue')"),
         lambda i: "LRS" in i["skuName"] and "GRS" not in i["skuName"])

    show("Bandwidth (internet egress)", query(f"serviceName eq 'Bandwidth' and {r}"),
         lambda i: "Out" in i["meterName"])

    ai = query(f"serviceFamily eq 'AI + Machine Learning' and {r}")
    show("Azure AI Language", ai, lambda i: "Language" in i["productName"] or "Text Analytics" in i["productName"])
    show("Azure AI Vision", ai, lambda i: "Vision" in i["productName"] and "Face" not in i["productName"])
    show("Azure AI Content Safety", ai, lambda i: "Content Safety" in i["productName"])

    show("Log Analytics / Application Insights", query(f"serviceName eq 'Log Analytics' and {r}"),
         lambda i: "Ingestion" in i["meterName"] or "Retention" in i["meterName"])

    show("Azure Cache for Redis (Basic/Standard C0-C1)", query(f"serviceName eq 'Redis Cache' and {r}"),
         lambda i: i["skuName"] in ("C0", "C1", "Basic C0", "Basic C1", "Standard C0", "Standard C1"))

    show("Azure Front Door (Standard)", query("serviceName eq 'Azure Front Door Service'"),
         lambda i: "Standard" in i["skuName"] and ("Data Transfer" in i["meterName"] or "Base" in i["meterName"]
                                                     or "Requests" in i["meterName"]))


if __name__ == "__main__":
    main()

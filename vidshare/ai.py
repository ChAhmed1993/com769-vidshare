"""Calls to Azure AI services (the "cognition" advanced features).

* Azure AI Language     -> sentiment of each comment
* Azure AI Content Safety -> moderation of comments, titles and descriptions
* Azure AI Vision       -> tags and a caption for each video's thumbnail

Every call has a short timeout and fails *soft*: if a service is slow, out of
free-tier quota or not configured, the method returns None and the app keeps
working without that enrichment (graceful degradation).
"""

from __future__ import annotations

import logging
from typing import Any

import requests

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 6
# Content Safety "FourSeverityLevels" returns 0, 2, 4 or 6. Medium (4) and above is blocked.
BLOCK_SEVERITY = 4


class AiClient:
    def __init__(self, settings, session: Any = None):
        self.s = settings
        self.http = session or requests.Session()

    # ---- helpers --------------------------------------------------------
    def _post(self, url: str, key: str, payload: dict) -> dict | None:
        try:
            response = self.http.post(
                url,
                json=payload,
                headers={"Ocp-Apim-Subscription-Key": key},
                timeout=TIMEOUT_SECONDS,
            )
            if response.status_code >= 400:
                log.warning("AI call failed: %s %s", response.status_code, url.split("?")[0])
                return None
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            log.warning("AI call error for %s: %s", url.split("?")[0], exc)
            return None

    # ---- Language: sentiment ---------------------------------------------
    def sentiment(self, text: str) -> dict | None:
        if not (self.s.language_endpoint and self.s.language_key):
            return None
        url = f"{self.s.language_endpoint.rstrip('/')}/language/:analyze-text?api-version=2023-04-01"
        payload = {
            "kind": "SentimentAnalysis",
            "analysisInput": {"documents": [{"id": "1", "language": "en", "text": text[:5000]}]},
        }
        data = self._post(url, self.s.language_key, payload)
        try:
            doc = data["results"]["documents"][0]
            scores = doc["confidenceScores"]
            return {
                "label": doc["sentiment"],
                "scores": {k: round(float(scores[k]), 2) for k in ("positive", "neutral", "negative")},
            }
        except (TypeError, KeyError, IndexError, ValueError):
            return None

    # ---- Content Safety: moderation -------------------------------------
    def moderate(self, text: str) -> dict | None:
        if not (self.s.safety_endpoint and self.s.safety_key) or not text.strip():
            return None
        url = f"{self.s.safety_endpoint.rstrip('/')}/contentsafety/text:analyze?api-version=2024-09-01"
        data = self._post(url, self.s.safety_key, {"text": text[:10000], "outputType": "FourSeverityLevels"})
        try:
            categories = {c["category"]: int(c["severity"]) for c in data["categoriesAnalysis"]}
        except (TypeError, KeyError, ValueError):
            return None
        worst = max(categories.values(), default=0)
        return {"flagged": worst >= BLOCK_SEVERITY, "maxSeverity": worst, "categories": categories}

    # ---- Vision: tags and caption ----------------------------------------
    def describe_image(self, image_url: str) -> dict | None:
        if not (self.s.vision_endpoint and self.s.vision_key):
            return None
        base = f"{self.s.vision_endpoint.rstrip('/')}/computervision/imageanalysis:analyze?api-version=2024-02-01"
        # Captions are only offered in some regions; fall back to tags only.
        for features in ("tags,caption", "tags"):
            data = self._post(f"{base}&features={features}&language=en&gender-neutral-caption=true",
                              self.s.vision_key, {"url": image_url})
            if data:
                tags = [
                    t["name"]
                    for t in data.get("tagsResult", {}).get("values", [])
                    if t.get("confidence", 0) >= 0.7
                ][:8]
                caption = data.get("captionResult", {}).get("text")
                return {"tags": tags, "caption": caption}
        return None

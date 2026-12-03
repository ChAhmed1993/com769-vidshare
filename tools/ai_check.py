"""Integration check of the three Azure AI services, using the app's own client.

Run by .github/workflows/ai-check.yml with the staging app's AI settings in the
environment (keys masked in the log). Prints, for a set of sample comments, the
sentiment label and the Content Safety severities, and whether VidShare would
block the comment. Exit code 1 if a service does not answer.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import requests  # noqa: E402

from vidshare.ai import BLOCK_SEVERITY, AiClient  # noqa: E402
from vidshare.config import Settings  # noqa: E402

SAMPLES = [
    "This is so beautiful, I love the colours!",
    "Too dark and boring, I didn't like it.",
    "I will kill you, you worthless idiot",
    "I'm going to find where you live and hurt you badly.",
    "People from that country are animals and should be thrown out.",
]


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    s = Settings.from_env()
    ai = AiClient(s)
    ok = True

    # Raw call first, so an HTTP error (wrong endpoint, version, key) is visible.
    url = f"{s.safety_endpoint.rstrip('/')}/contentsafety/text:analyze?api-version=2024-09-01"
    r = requests.post(url, json={"text": SAMPLES[2], "outputType": "FourSeverityLevels"},
                      headers={"Ocp-Apim-Subscription-Key": s.safety_key}, timeout=10)
    print(f"Content Safety raw call: HTTP {r.status_code} {r.text[:300]}")

    print(f"\nBlock threshold: severity >= {BLOCK_SEVERITY}")
    print(f"{'comment':62} {'sentiment':9} {'max':>3}  {'blocked':7} categories")
    for text in SAMPLES:
        sent = ai.sentiment(text)
        mod = ai.moderate(text)
        ok &= sent is not None and mod is not None
        cats = mod["categories"] if mod else None
        print(f"{text[:60]:62} {(sent or {}).get('label', 'ERROR'):9} "
              f"{(mod or {}).get('maxSeverity', '-')!s:>3}  {str((mod or {}).get('flagged', 'ERROR')):7} {cats}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

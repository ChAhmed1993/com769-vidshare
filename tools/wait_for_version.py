"""Poll /api/health until the expected version is live (used by the CD pipeline).

    python tools/wait_for_version.py https://<app-host> <short-sha>
Exits 1 if the new version is not healthy within ~5 minutes.
"""

import json
import sys
import time
import urllib.request

base, expected = sys.argv[1].rstrip("/"), sys.argv[2]
deadline = time.time() + 300
last = "no response"
while time.time() < deadline:
    try:
        with urllib.request.urlopen(f"{base}/api/health", timeout=20) as r:
            data = json.load(r)
            last = data
            if data.get("status") == "ok" and data.get("version") == expected:
                print(f"Healthy: {data}")
                sys.exit(0)
    except Exception as exc:  # noqa: BLE001
        last = str(exc)
    time.sleep(10)
print(f"Version {expected} not healthy in time. Last: {last}")
sys.exit(1)

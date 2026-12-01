import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vidshare.auth import User  # noqa: E402
from vidshare.cache import TTLCache  # noqa: E402
from vidshare.config import Settings  # noqa: E402
from vidshare.media import FakeMediaStore  # noqa: E402
from vidshare.repo import InMemoryRepo  # noqa: E402
from vidshare.service import VidShareService  # noqa: E402


class FakeAi:
    """Predictable stand-in for Azure AI services."""

    def __init__(self):
        self.block_words = {"hateful"}
        self.calls = []

    def moderate(self, text):
        self.calls.append(("moderate", text))
        flagged = any(w in text.lower() for w in self.block_words)
        return {"flagged": flagged, "maxSeverity": 4 if flagged else 0, "categories": {}}

    def sentiment(self, text):
        self.calls.append(("sentiment", text))
        label = "positive" if "love" in text.lower() else "neutral"
        return {"label": label, "scores": {"positive": 0.9, "neutral": 0.1, "negative": 0.0}}

    def describe_image(self, url):
        self.calls.append(("vision", url))
        return {"tags": ["outdoor", "person"], "caption": "a person walking outside"}


class Clock:
    def __init__(self, t=1_765_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class Ids:
    def __init__(self):
        self.n = 0

    def __call__(self):
        self.n += 1
        return f"{self.n:032x}"


@pytest.fixture
def settings():
    return Settings(environment="test", prefix="t-", feed_cache_seconds=0, max_upload_mb=10)


@pytest.fixture
def svc(settings):
    return VidShareService(
        settings, InMemoryRepo(), FakeMediaStore(), FakeAi(),
        clock=Clock(), new_id=Ids(), feed_cache=TTLCache(0),
    )


@pytest.fixture
def alice():
    return User(id="github:1", name="alice", provider="github")


@pytest.fixture
def bob():
    return User(id="github:2", name="bob", provider="github")


def upload_and_create(svc, user, title="My clip", size=1024, thumb=True, ctype="video/mp4", **extra):
    """Simulate the browser: get upload URLs, 'upload' to blob, then save metadata."""
    up = svc.request_upload(user, {"contentType": ctype, "sizeBytes": size})
    vid = up["videoId"]
    ext = {"video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov"}[ctype]
    svc.media.blobs[(svc.s.video_blob_container, f"{vid}{ext}")] = size
    if thumb:
        svc.media.blobs[(svc.s.thumb_blob_container, f"{vid}.jpg")] = 2000
    body = {"videoId": vid, "contentType": ctype, "title": title, "durationSec": 12.34, **extra}
    video, job = svc.create_video(user, body)
    return vid, video, job

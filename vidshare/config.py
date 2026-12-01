"""Application settings, read once from environment variables (app settings).

Keeping configuration outside the code follows the twelve-factor "config"
principle covered in the Docker and Kubernetes lectures: the same build is
promoted from staging to production, and only the settings change.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _build_version() -> str:
    try:
        from ._build import VERSION  # written by the CI/CD pipeline
    except ImportError:  # pragma: no cover
        return "dev"
    return VERSION


def _int(value: str | None, default: int) -> int:
    try:
        return int(value) if value not in (None, "") else default
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """All runtime settings for one deployment (staging or production)."""

    environment: str = "local"
    # Prefix for every container, blob container and queue, so staging and
    # production can share one free-tier Cosmos DB account and storage account
    # without touching each other's data (e.g. "stg-" for staging, "" for prod).
    prefix: str = ""

    cosmos_endpoint: str = ""
    cosmos_key: str = ""
    cosmos_database: str = "vidshare"

    storage_connection: str = ""

    max_upload_mb: int = 100
    upload_sas_minutes: int = 15
    read_sas_minutes: int = 60

    language_endpoint: str = ""
    language_key: str = ""
    vision_endpoint: str = ""
    vision_key: str = ""
    safety_endpoint: str = ""
    safety_key: str = ""

    # Seconds to cache the first page of the public feed in memory
    # (cache-aside pattern). 0 disables the cache.
    feed_cache_seconds: int = 15

    # Easy Auth sets WEBSITE_AUTH_ENABLED=True when built-in authentication is
    # switched on for the Function App. Only then are X-MS-CLIENT-PRINCIPAL
    # headers trustworthy, because the platform strips spoofed copies.
    # infra/easyauth.sh also sets EASY_AUTH_ENABLED=true right after turning
    # authentication on, in case a hosting plan does not inject the variable.
    easy_auth_enabled: bool = False
    # Local development and tests only: accept an "X-Dev-User: id:name" header.
    allow_dev_auth: bool = False

    app_version: str = "dev"

    # ---- derived names -------------------------------------------------
    @property
    def videos_container(self) -> str:
        return f"{self.prefix}videos"

    @property
    def comments_container(self) -> str:
        return f"{self.prefix}comments"

    @property
    def ratings_container(self) -> str:
        return f"{self.prefix}ratings"

    @property
    def video_blob_container(self) -> str:
        return f"{self.prefix}videos"

    @property
    def thumb_blob_container(self) -> str:
        return f"{self.prefix}thumbnails"

    @property
    def jobs_queue(self) -> str:
        return f"{self.prefix}video-jobs"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Settings":
        e = os.environ if env is None else env
        return cls(
            environment=e.get("APP_ENVIRONMENT", "local"),
            prefix=e.get("APP_PREFIX", ""),
            cosmos_endpoint=e.get("COSMOS_ENDPOINT", ""),
            cosmos_key=e.get("COSMOS_KEY", ""),
            cosmos_database=e.get("COSMOS_DATABASE", "vidshare"),
            storage_connection=e.get("MEDIA_STORAGE_CONNECTION", "")
            or e.get("AzureWebJobsStorage", ""),
            max_upload_mb=_int(e.get("MAX_UPLOAD_MB"), 100),
            upload_sas_minutes=_int(e.get("UPLOAD_SAS_MINUTES"), 15),
            read_sas_minutes=_int(e.get("READ_SAS_MINUTES"), 60),
            language_endpoint=e.get("LANGUAGE_ENDPOINT", ""),
            language_key=e.get("LANGUAGE_KEY", ""),
            vision_endpoint=e.get("VISION_ENDPOINT", ""),
            vision_key=e.get("VISION_KEY", ""),
            safety_endpoint=e.get("CONTENT_SAFETY_ENDPOINT", ""),
            safety_key=e.get("CONTENT_SAFETY_KEY", ""),
            feed_cache_seconds=_int(e.get("FEED_CACHE_SECONDS"), 15),
            easy_auth_enabled=_bool(e.get("WEBSITE_AUTH_ENABLED")) or _bool(e.get("EASY_AUTH_ENABLED")),
            allow_dev_auth=_bool(e.get("ALLOW_DEV_AUTH")),
            app_version=e.get("APP_VERSION") or _build_version(),
        )
